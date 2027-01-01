// SPDX-License-Identifier: GPL-2.0-only
package main

import (
	"bytes"
	"errors"
	"fmt"
	"math/rand"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

const testSuperSize = int64(11811160064)

func idle(string) error { return nil }

// Sparse, so an eleven gigabyte super costs only the blocks a test writes.
func superFile(t *testing.T, metadata []byte) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "super.img")
	if err := os.WriteFile(path, metadata, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Truncate(path, testSuperSize); err != nil {
		t.Fatal(err)
	}
	return path
}

func preparedDrivers(t *testing.T, vendor, system int) string {
	t.Helper()
	root := t.TempDir()
	random := rand.New(rand.NewSource(int64(vendor)*31 + int64(system)))
	for name, size := range map[string]int{"vendor_dlkm": vendor, "system_dlkm": system} {
		data := make([]byte, size*partitionGrain)
		random.Read(data)
		if err := os.WriteFile(filepath.Join(root, name+".img"), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	return root
}

func approve(t *testing.T, super, slot, prepared string) (string, *slotPlan) {
	t.Helper()
	plan, err := planSlot(super, slot, prepared)
	if err != nil {
		t.Fatal(err)
	}
	var text bytes.Buffer
	plan.describe(&text)
	path := filepath.Join(t.TempDir(), "plan.txt")
	if err := os.WriteFile(path, text.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	return path, plan
}

func readExtents(t *testing.T, path string, extents []lpExtent) []byte {
	t.Helper()
	f, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	var out []byte
	for _, e := range extents {
		data := make([]byte, e.Count*512)
		if _, err := f.ReadAt(data, int64(e.Start*512)); err != nil {
			t.Fatal(err)
		}
		out = append(out, data...)
	}
	return out
}

func TestSlotInstallKeepsRunningSlotOnCapturedLayout(t *testing.T) {
	metadata := golden(t, "onyx-ota-metadata")
	for _, slot := range []string{"_a", "_b"} {
		t.Run(slot, func(t *testing.T) {
			super := superFile(t, metadata)
			index, _ := slotIndex(slot)
			source, err := readLP(super, index)
			if err != nil {
				t.Fatal(err)
			}
			// Mark both ends of every block range the running slot uses.
			f, err := os.OpenFile(super, os.O_RDWR, 0)
			if err != nil {
				t.Fatal(err)
			}
			marks := make(map[int64]string)
			for _, p := range source.Partitions {
				if p.Group == "cow" {
					continue
				}
				for i, e := range p.Extents {
					for _, sector := range []uint64{e.Start, e.Start + e.Count - 1} {
						text := fmt.Sprintf("%-64s", fmt.Sprintf("%s/%d/%d", p.Name, i, sector))
						marks[int64(sector*512)] = text
						if _, err := f.WriteAt([]byte(text), int64(sector*512)); err != nil {
							t.Fatal(err)
						}
					}
				}
			}
			f.Close()
			before := readExtents(t, super, []lpExtent{{0, 2048, 0}})
			prepared := preparedDrivers(t, 77, 13)
			approved, plan := approve(t, super, slot, prepared)
			if err := applySlot(super, slot, prepared, approved, idle); err != nil {
				t.Fatal(err)
			}
			f, _ = os.Open(super)
			defer f.Close()
			for offset, text := range marks {
				got := make([]byte, len(text))
				if _, err := f.ReadAt(got, offset); err != nil || string(got) != text {
					t.Fatalf("running slot block changed at %d: %q", offset, got)
				}
			}
			// Nothing but the other slot's two table copies may change.
			after := readExtents(t, super, []lpExtent{{0, 2048, 0}})
			for _, base := range []uint64{12288, 12288 + source.SlotCount*source.Maximum} {
				start := base + uint64(plan.TargetIndex)*source.Maximum
				clear(before[start : start+source.Maximum])
				clear(after[start : start+source.Maximum])
			}
			if !bytes.Equal(before, after) {
				t.Fatal("unrelated super metadata changed")
			}
			other := map[string]string{"_a": "_b", "_b": "_a"}[slot]
			written, err := readLP(super, plan.TargetIndex)
			if err != nil {
				t.Fatal(err)
			}
			for _, base := range driverPartitions {
				want, _ := os.ReadFile(filepath.Join(prepared, base+".img"))
				if !bytes.Equal(readExtents(t, super, written.find(base+other).Extents), want) {
					t.Fatalf("%s is not the prepared image", base)
				}
			}
			for _, p := range written.Partitions {
				if strings.Contains(p.Name, "cow") || !strings.HasSuffix(p.Name, other) {
					t.Fatalf("unexpected target partition %s", p.Name)
				}
			}
			// The next kernel update installs back into the original slot.
			next := preparedDrivers(t, 30, 9)
			approved, _ = approve(t, super, other, next)
			if err := applySlot(super, other, next, approved, idle); err != nil {
				t.Fatal(err)
			}
			if !bytes.Equal(readExtents(t, super, written.find("vendor_dlkm"+other).Extents), must(os.ReadFile(filepath.Join(prepared, "vendor_dlkm.img")))) {
				t.Fatal("a second install damaged the slot it ran from")
			}
			externalSlotCheck(t, super, slot, next)
		})
	}
}

func must(data []byte, err error) []byte {
	if err != nil {
		panic(err)
	}
	return data
}

// AOSP's own liblp must accept the table and extract identical images.
func externalSlotCheck(t *testing.T, super, slot, prepared string) {
	t.Helper()
	tools := os.Getenv("ONYX_TEST_LPTOOLS")
	if tools == "" {
		t.Log("set ONYX_TEST_LPTOOLS to AOSP's host tools for the independent liblp check")
		return
	}
	index, _ := slotIndex(slot)
	for i := 0; i < 2; i++ {
		if out, err := exec.Command(filepath.Join(tools, "lpdump"), "-slot", fmt.Sprint(i), super).CombinedOutput(); err != nil || !bytes.Contains(out, []byte("vendor_dlkm"+[]string{"_a", "_b"}[i])) {
			t.Fatalf("lpdump rejected slot %d: %v\n%s", i, err, out)
		}
	}
	for _, base := range driverPartitions {
		dir := t.TempDir()
		if out, err := exec.Command(filepath.Join(tools, "lpunpack"), "--slot="+fmt.Sprint(index), "--partition="+base+slot, super, dir).CombinedOutput(); err != nil {
			t.Fatalf("lpunpack: %v\n%s", err, out)
		}
		if !bytes.Equal(must(os.ReadFile(filepath.Join(dir, base+slot+".img"))), must(os.ReadFile(filepath.Join(prepared, base+".img")))) {
			t.Fatalf("AOSP lpunpack extracted different %s contents", base)
		}
	}
	t.Log("AOSP lpdump and lpunpack agree")
}

// Arbitrary ROM sizes, fragmentation, leftovers and free space. A plain sector
// ownership map, sharing no code with the planner, judges every accepted plan.
func TestSlotPlanOnRandomLayouts(t *testing.T) {
	const unit = 128 // 64 KiB in sectors.
	template, err := readLP(superFile(t, golden(t, "onyx-ota-metadata")), 0)
	if err != nil {
		t.Fatal(err)
	}
	images := make(map[[2]int]string)
	accepted, reclaimed, split, rejected := 0, 0, 0, 0
	for seed := int64(0); seed < 3000; seed++ {
		r := rand.New(rand.NewSource(seed))
		slot, other := "_a", "_b"
		if r.Intn(2) == 1 {
			slot, other = other, slot
		}
		index, _ := slotIndex(slot)
		m := *template
		units := (m.Size - m.First) / unit
		if r.Intn(6) != 0 { // Small supers exercise nearly-full layouts.
			units = uint64(500 + r.Intn(3000))
			m.Size = m.First + units*unit
			m.Device = append([]byte(nil), m.Device...)
			le.PutUint64(m.Device[16:], m.Size*512)
		}
		le.PutUint32(m.Device[8:], uint32([]int{4096, 1 << 20}[r.Intn(2)]))
		names := []string{"system", "vendor", "vendor_dlkm", "system_dlkm", "product", "odm", "system_ext", "mi_ext"}[:4+r.Intn(5)]
		m.Groups = []lpGroup{{"default", 0}, {"rom" + slot, 0}, {"cow", 0}}
		m.Partitions = nil
		if r.Intn(3) == 0 { // A factory table lists the empty other slot too.
			m.Groups = append(m.Groups, lpGroup{"rom" + other, 0})
			m.Partitions = append(m.Partitions, lpPartition{Name: "system" + other, Attributes: 1, Group: "rom" + other})
		}
		// Deal shuffled, randomly sized pieces to partitions, leftovers or nobody.
		pieces := make(map[string][]lpExtent)
		owner := make([]string, units)
		freeBias := r.Intn(4)
		for at := uint64(0); at < units; {
			n := min(units-at, uint64(1+r.Intn(int(units/20)+1)))
			pick := r.Intn(len(names) + 2 + freeBias)
			if pick < len(names) || pick == len(names) {
				name := "odm" + slot + "-cow"
				if pick < len(names) {
					name = names[pick] + slot
				}
				pieces[name] = append(pieces[name], lpExtent{Start: m.First + at*unit, Count: n * unit})
				for i := at; i < at+n; i++ {
					owner[i] = name
				}
			}
			at += n
		}
		complete := true
		for _, name := range append(names, "cow") {
			group := "rom" + slot
			full := name + slot
			if name == "cow" {
				full, group = "odm"+slot+"-cow", "cow"
			}
			extents := pieces[full]
			r.Shuffle(len(extents), func(i, j int) { extents[i], extents[j] = extents[j], extents[i] })
			logical := uint64(0)
			for i := range extents {
				extents[i].Logical = logical
				logical += extents[i].Count
			}
			complete = complete && (len(extents) != 0 || name == "cow" || name == "product" || name == "odm" || name == "system_ext" || name == "mi_ext")
			if len(extents) != 0 || name != "cow" {
				m.Partitions = append(m.Partitions, lpPartition{Name: full, Attributes: uint32([]int{1, 5}[r.Intn(2)]), Group: group, Extents: extents})
			}
		}
		if !complete {
			continue
		}
		table, err := m.serialize()
		if err != nil {
			t.Fatal(err)
		}
		disk := golden(t, "onyx-ota-metadata")
		for copyIndex := uint64(0); copyIndex < 2; copyIndex++ {
			copy(disk[12288+(copyIndex*m.SlotCount+uint64(index))*m.Maximum:], table)
		}
		path := filepath.Join(t.TempDir(), "super.img")
		if err := os.WriteFile(path, disk, 0600); err != nil {
			t.Fatal(err)
		}
		size := [2]int{1 + r.Intn(16), 1 + r.Intn(5)}
		if images[size] == "" {
			images[size] = preparedDrivers(t, size[0], size[1])
		}
		plan, err := planSlot(path, slot, images[size])
		if err != nil {
			if !strings.Contains(err.Error(), "free super storage") {
				t.Fatalf("seed %d: %v", seed, err)
			}
			// A refusal must be true: whole free mebibytes really are too few.
			usable := 0
			for at := (m.First + 2047) / 2048 * 2048; at+2048 <= m.Size; at += 2048 {
				free := true
				for s := at; s < at+2048; s += unit {
					who := owner[(s-m.First)/unit]
					free = free && (who == "" || strings.HasSuffix(who, "-cow"))
				}
				if free {
					usable++
				}
			}
			if usable >= size[0]+size[1] {
				t.Fatalf("seed %d refused although %d MiB of %d were free", seed, usable, size[0]+size[1])
			}
			rejected++
			continue
		}
		accepted++
		if plan.Reclaimed {
			reclaimed++
		}
		taken := make(map[uint64]bool)
		for base, image := range plan.Images {
			if len(image.Extents) > 1 {
				split++
			}
			total := uint64(0)
			for _, e := range image.Extents {
				total += e.Count
				for s := e.Start; s < e.Start+e.Count; s += unit {
					if s < m.First || s+unit > m.Size {
						t.Fatalf("seed %d: %s leaves super", seed, base)
					}
					who := owner[(s-m.First)/unit]
					if taken[s] || (who != "" && !(plan.Reclaimed && strings.HasSuffix(who, "-cow"))) {
						t.Fatalf("seed %d: %s would overwrite %q", seed, base, who)
					}
					taken[s] = true
				}
			}
			want := size[0]
			if base == "system_dlkm" {
				want = size[1]
			}
			if total != uint64(want)*2048 {
				t.Fatalf("seed %d: %s has the wrong size", seed, base)
			}
		}
	}
	t.Logf("accepted %d, reclaimed %d, split images %d, truthful refusals %d", accepted, reclaimed, split, rejected)
	if accepted < 500 || reclaimed < 20 || split < 20 || rejected < 50 {
		t.Fatal("random layouts no longer cover every outcome")
	}
}

func TestSlotInstallStopsBeforeWriting(t *testing.T) {
	cases := map[string]struct {
		want    string
		runtime func(string) error
		damage  func(t *testing.T, super, prepared, approved string)
	}{
		"other slot is mapped": {"live mapping", func(slot string) error {
			return checkSlotRuntimeWith(slot, func() error { return nil }, func() ([]string, error) {
				return []string{"vendor_dlkm_a", "system_dlkm_a", "system_b"}, nil
			})
		}, nil},
		"update pending": {"pending update", func(slot string) error {
			return checkSlotRuntimeWith(slot, func() error { return errors.New("pending update") }, liveDMNames)
		}, nil},
		"image replaced after approval": {"plan changed", idle, func(t *testing.T, super, prepared, approved string) {
			if err := os.WriteFile(filepath.Join(prepared, "vendor_dlkm.img"), make([]byte, partitionGrain), 0600); err != nil {
				t.Fatal(err)
			}
		}},
		"damaged active table": {"metadata", idle, func(t *testing.T, super, prepared, approved string) {
			f, err := os.OpenFile(super, os.O_RDWR, 0)
			if err != nil {
				t.Fatal(err)
			}
			defer f.Close()
			if _, err = f.WriteAt([]byte{0xff}, 12288+300); err != nil {
				t.Fatal(err)
			}
		}},
	}
	for name, tc := range cases {
		t.Run(name, func(t *testing.T) {
			super := superFile(t, golden(t, "onyx-ota-metadata"))
			prepared := preparedDrivers(t, 3, 2)
			approved, plan := approve(t, super, "_a", prepared)
			if tc.damage != nil {
				tc.damage(t, super, prepared, approved)
			}
			before := readExtents(t, super, []lpExtent{{0, 2048, 0}})
			err := applySlot(super, "_a", prepared, approved, tc.runtime)
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("error = %v, want %q", err, tc.want)
			}
			if !bytes.Equal(before, readExtents(t, super, []lpExtent{{0, 2048, 0}})) {
				t.Fatal("metadata changed")
			}
			for _, image := range plan.Images {
				for _, b := range readExtents(t, super, image.Extents) {
					if b != 0 {
						t.Fatal("partition data was written")
					}
				}
			}
		})
	}
}

func TestSlotSourceRejectsUnaccountedStorage(t *testing.T) {
	good := func() *lpMetadata {
		m, err := readLP(superFile(t, golden(t, "onyx-ota-metadata")), 0)
		if err != nil {
			t.Fatal(err)
		}
		return m
	}
	if err := checkSlotSource(good(), "_a"); err != nil {
		t.Fatal(err)
	}
	for name, change := range map[string]func(*lpMetadata){
		"scratch overlay": func(m *lpMetadata) {
			m.Partitions = append(m.Partitions, lpPartition{Name: "scratch", Group: "default", Extents: []lpExtent{{m.Size - 8, 8, 0}}})
		},
		"overlay flag":   func(m *lpMetadata) { m.HeaderFlags = 3 },
		"zero extent":    func(m *lpMetadata) { m.ZeroExtents = true },
		"double booking": func(m *lpMetadata) { m.Partitions[1].Extents[0] = m.Partitions[0].Extents[0] },
		"missing system": func(m *lpMetadata) { m.find("system_a").Extents = nil },
	} {
		m := good()
		change(m)
		if checkSlotSource(m, "_a") == nil {
			t.Errorf("accepted %s", name)
		}
	}
}

func TestOptionalModulesNeverIncludeDrivers(t *testing.T) {
	p := &kernelPackage{Modules: map[string]kernelModule{
		"kheaders": {File: "kheaders.ko", Kind: "gki"}, "nfs": {File: "nfs.ko", Kind: "gki"},
		"rom_gki": {File: "rom_gki.ko", Kind: "gki"}, "wlan": {File: "wlan.ko", Kind: "platform"}}}
	if got := fmt.Sprint(p.optionalModules(1, nil)); got != "map[kheaders:true]" {
		t.Fatal(got)
	}
	if got := fmt.Sprint(p.optionalModules(2, []string{"rom-gki.ko", "wlan.ko"})); got != "map[kheaders:true nfs:true]" {
		t.Fatal(got)
	}
}
