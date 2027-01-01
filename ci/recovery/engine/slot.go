// SPDX-License-Identifier: GPL-2.0-only
package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
)

// Install into the other slot the way a Virtual A/B update lays out storage:
// derive its table from the running slot's table, give the driver partitions
// newly allocated blocks, and leave every block the running slot uses alone.
// This follows liblp's UpdateMetadataForInPlaceSnapshot and GetFreeRegions.
// It needs no snapshot because the new drivers never replace existing blocks.

const partitionGrain = 1 << 20

var driverPartitions = []string{"vendor_dlkm", "system_dlkm"}

type slotPlan struct {
	SourceDigest string
	TargetIndex  int
	Table        []byte // One complete, padded metadata slot.
	Target       *lpMetadata
	Images       map[string]plannedImage
	Reclaimed    bool
}

type plannedImage struct {
	Path    string
	SHA     string
	Extents []lpExtent
}

type region struct{ Start, End uint64 }

func slotIndex(slot string) (int, error) {
	switch slot {
	case "_a":
		return 0, nil
	case "_b":
		return 1, nil
	}
	return 0, fmt.Errorf("invalid active slot")
}

func (m *lpMetadata) find(name string) *lpPartition {
	for i := range m.Partitions {
		if m.Partitions[i].Name == name {
			return &m.Partitions[i]
		}
	}
	return nil
}

// The running slot's table is the allocation authority. Reject anything whose
// storage this installer could not account for completely.
func checkSlotSource(m *lpMetadata, slot string) error {
	if m.HeaderFlags != 1 || m.ZeroExtents {
		return fmt.Errorf("slot installation requires a plain Virtual A/B table")
	}
	var used []lpExtent
	for _, p := range m.Partitions {
		if len(p.Extents) == 0 {
			continue
		}
		if p.Group != "cow" && !strings.HasSuffix(p.Name, slot) {
			return fmt.Errorf("unexpected allocated partition in the active table: %s", p.Name)
		}
		if strings.HasSuffix(p.Name, slot) && !strings.HasSuffix(p.Group, slot) {
			return fmt.Errorf("partition %s is outside its slot group", p.Name)
		}
		for _, e := range p.Extents {
			for _, other := range used {
				if overlap(e, other) {
					return fmt.Errorf("active table allocates the same blocks twice: %s", p.Name)
				}
			}
			used = append(used, e)
		}
	}
	for _, base := range append([]string{"system", "vendor"}, driverPartitions...) {
		if p := m.find(base + slot); p == nil || len(p.Extents) == 0 {
			return fmt.Errorf("active logical partition missing: %s", base+slot)
		}
	}
	return nil
}

func freeRegions(m *lpMetadata, reclaimCOW bool) []region {
	var used []region
	for _, p := range m.Partitions {
		if reclaimCOW && p.Group == "cow" {
			continue
		}
		for _, e := range p.Extents {
			used = append(used, region{e.Start, e.Start + e.Count})
		}
	}
	sort.Slice(used, func(i, j int) bool { return used[i].Start < used[j].Start })
	grain := max(uint64(partitionGrain), uint64(le.Uint32(m.Device[8:]))) / 512
	var free []region
	add := func(start, end uint64) {
		start, end = aligned(start, grain), end/grain*grain
		if start < end {
			free = append(free, region{start, end})
		}
	}
	next := m.First
	for _, u := range used {
		if u.Start > next {
			add(next, u.Start)
		}
		next = max(next, u.End)
	}
	if next < m.Size {
		add(next, m.Size)
	}
	return free
}

// Use the smallest single region that fits, otherwise the fewest large ones.
func allocate(free []region, sectors uint64) ([]lpExtent, []region, bool) {
	best := -1
	for i, r := range free {
		if r.End-r.Start >= sectors && (best < 0 || r.End-r.Start < free[best].End-free[best].Start) {
			best = i
		}
	}
	free = append([]region(nil), free...)
	if best >= 0 {
		e := lpExtent{free[best].Start, sectors, 0}
		free[best].Start += sectors
		return []lpExtent{e}, free, true
	}
	sort.SliceStable(free, func(i, j int) bool { return free[i].End-free[i].Start > free[j].End-free[j].Start })
	var extents []lpExtent
	logical := uint64(0)
	for i := range free {
		n := min(free[i].End-free[i].Start, sectors-logical)
		if n == 0 {
			break
		}
		extents = append(extents, lpExtent{free[i].Start, n, logical})
		free[i].Start += n
		logical += n
	}
	return extents, free, logical == sectors
}

func planSlot(super, slot, prepared string) (*slotPlan, error) {
	index, err := slotIndex(slot)
	if err != nil {
		return nil, err
	}
	source, err := readLP(super, index)
	if err != nil {
		return nil, fmt.Errorf("active logical metadata: %w", err)
	}
	if err = checkSlotSource(source, slot); err != nil {
		return nil, err
	}
	other := []string{"_b", "_a"}[index]
	plan := &slotPlan{SourceDigest: source.Digest, TargetIndex: 1 - index, Images: make(map[string]plannedImage)}
	sizes := make(map[string]uint64)
	total := uint64(0)
	for _, base := range driverPartitions {
		path := filepath.Join(prepared, base+".img")
		info, err := os.Lstat(path)
		if err != nil {
			return nil, err
		}
		if !info.Mode().IsRegular() || info.Size() <= 0 || info.Size()%partitionGrain != 0 {
			return nil, fmt.Errorf("invalid prepared image size: %s", base)
		}
		digest, err := fileSHA(path)
		if err != nil {
			return nil, err
		}
		sizes[base] = uint64(info.Size()) / 512
		total += sizes[base]
		plan.Images[base] = plannedImage{Path: path, SHA: digest}
	}
	// Prefer space nobody claims. Finished updates leave their copy-on-write
	// storage listed; libsnapshot reclaims that too once no update is pending.
	placed := false
	available := uint64(0)
	for _, reclaim := range []bool{false, true} {
		free := freeRegions(source, reclaim)
		available = 0
		for _, r := range free {
			available += r.End - r.Start
		}
		placed = true
		for _, base := range driverPartitions {
			image := plan.Images[base]
			var ok bool
			image.Extents, free, ok = allocate(free, sizes[base])
			plan.Images[base] = image
			placed = placed && ok
		}
		if placed {
			plan.Reclaimed = reclaim
			break
		}
	}
	if !placed {
		return nil, fmt.Errorf("drivers need %d bytes of free super storage but only %d are available", total*512, available*512)
	}
	target := *source
	target.Partitions, target.Groups = nil, nil
	for _, g := range source.Groups {
		if g.Name == "cow" || strings.HasSuffix(g.Name, other) {
			continue
		}
		if strings.HasSuffix(g.Name, slot) {
			g.Name = strings.TrimSuffix(g.Name, slot) + other
		}
		target.Groups = append(target.Groups, g)
	}
	for _, p := range source.Partitions {
		if !strings.HasSuffix(p.Name, slot) {
			continue
		}
		base := strings.TrimSuffix(p.Name, slot)
		p.Name, p.Group, p.GroupFlags = base+other, strings.TrimSuffix(p.Group, slot)+other, 0
		p.Attributes &^= 2 // The name is already resolved.
		if le.Uint16(source.Header[6:]) >= 1 {
			p.Attributes |= 4
		}
		if image, ok := plan.Images[base]; ok {
			p.Extents = image.Extents
		}
		target.Partitions = append(target.Partitions, p)
	}
	if plan.Table, err = target.serialize(); err != nil {
		return nil, err
	}
	sum := sha256.Sum256(plan.Table[:le.Uint32(plan.Table[8:])+le.Uint32(plan.Table[44:])])
	target.Digest = hex.EncodeToString(sum[:])
	plan.Target = &target
	return plan, plan.verify(source, slot)
}

func (m *lpMetadata) serialize() ([]byte, error) {
	var parts, extents, groups []byte
	index := make(map[string]uint32)
	limits := make(map[string]uint64)
	name := func(row []byte, value string) error {
		if len(value) == 0 || len(value) > 36 || !lpName.MatchString(value) {
			return fmt.Errorf("logical partition name is too long: %s", value)
		}
		copy(row, value)
		return nil
	}
	for _, g := range m.Groups {
		if _, seen := index[g.Name]; seen {
			return nil, fmt.Errorf("duplicate logical partition group")
		}
		row := make([]byte, 48)
		if err := name(row, g.Name); err != nil {
			return nil, err
		}
		le.PutUint64(row[40:], g.Max)
		index[g.Name], limits[g.Name] = uint32(len(groups)/48), g.Max
		groups = append(groups, row...)
	}
	used := make(map[string]uint64)
	for _, p := range m.Partitions {
		group, ok := index[p.Group]
		if !ok {
			return nil, fmt.Errorf("partition %s has no group", p.Name)
		}
		row := make([]byte, 52)
		if err := name(row, p.Name); err != nil {
			return nil, err
		}
		le.PutUint32(row[36:], p.Attributes)
		le.PutUint32(row[40:], uint32(len(extents)/24))
		le.PutUint32(row[44:], uint32(len(p.Extents)))
		le.PutUint32(row[48:], group)
		parts = append(parts, row...)
		for _, e := range p.Extents {
			row := make([]byte, 24)
			le.PutUint64(row, e.Count)
			le.PutUint64(row[12:], e.Start)
			extents = append(extents, row...)
			used[p.Group] += e.Count * 512
		}
	}
	for group, bytes := range used {
		if limits[group] != 0 && bytes > limits[group] {
			return nil, fmt.Errorf("partition group %s would exceed its %d byte limit", group, limits[group])
		}
	}
	tables := append(append(append(append([]byte(nil), parts...), extents...), groups...), m.Device...)
	header := append([]byte(nil), m.Header...)
	offset := uint32(0)
	for i, table := range []struct {
		data   []byte
		stride uint32
	}{{parts, 52}, {extents, 24}, {groups, 48}, {m.Device, 64}} {
		le.PutUint32(header[80+i*12:], offset)
		le.PutUint32(header[84+i*12:], uint32(len(table.data))/table.stride)
		le.PutUint32(header[88+i*12:], table.stride)
		offset += uint32(len(table.data))
	}
	le.PutUint32(header[44:], uint32(len(tables)))
	sum := sha256.Sum256(tables)
	copy(header[48:80], sum[:])
	clear(header[12:44])
	sum = sha256.Sum256(header)
	copy(header[12:44], sum[:])
	if uint64(len(header)+len(tables)) > m.Maximum {
		return nil, fmt.Errorf("logical metadata would exceed its reserved size")
	}
	result := make([]byte, m.Maximum)
	copy(result[copy(result, header):], tables)
	return result, nil
}

// Independently recheck the finished plan: only the driver partitions move,
// and none of their new blocks belongs to anything the running slot uses.
func (p *slotPlan) verify(source *lpMetadata, slot string) error {
	other := []string{"_a", "_b"}[p.TargetIndex]
	count := 0
	for _, old := range source.Partitions {
		if !strings.HasSuffix(old.Name, slot) {
			continue
		}
		count++
		base := strings.TrimSuffix(old.Name, slot)
		updated := p.Target.find(base + other)
		if updated == nil {
			return fmt.Errorf("planned table lost %s", base)
		}
		image, moved := p.Images[base]
		if !moved {
			if fmt.Sprint(updated.Extents) != fmt.Sprint(old.Extents) {
				return fmt.Errorf("planned table moved %s", base)
			}
			continue
		}
		logical := uint64(0)
		for _, e := range image.Extents {
			if e.Count == 0 || e.Logical != logical || e.Start < p.Target.First || e.Start > p.Target.Size || e.Count > p.Target.Size-e.Start {
				return fmt.Errorf("planned %s storage is outside super", base)
			}
			logical += e.Count
		}
		for _, used := range source.Partitions {
			if used.Group == "cow" && p.Reclaimed {
				continue
			}
			for _, a := range image.Extents {
				for _, b := range used.Extents {
					if overlap(a, b) {
						return fmt.Errorf("planned %s storage overlaps %s", base, used.Name)
					}
				}
			}
		}
	}
	if count != len(p.Target.Partitions) {
		return fmt.Errorf("planned table has unexpected partitions")
	}
	a, b := p.Images["vendor_dlkm"].Extents, p.Images["system_dlkm"].Extents
	all := append(append([]lpExtent(nil), a...), b...)
	for i := range all {
		for _, e := range all[i+1:] {
			if overlap(all[i], e) {
				return fmt.Errorf("planned driver partitions overlap")
			}
		}
	}
	return nil
}

func (p *slotPlan) describe(out io.Writer) {
	fmt.Fprintf(out, "Source table %s\nTarget table %s\nReclaims finished update storage: %t\n", p.SourceDigest, p.Target.Digest, p.Reclaimed)
	for _, base := range driverPartitions {
		fmt.Fprintf(out, "%s %s", base, p.Images[base].SHA)
		for _, e := range p.Images[base].Extents {
			fmt.Fprintf(out, " %d+%d", e.Start, e.Count)
		}
		fmt.Fprintln(out)
	}
}

// Refuse to touch blocks another live mapping could still reference.
func checkInactiveSlotIdle(slot string, names []string) error {
	other := map[string]string{"_a": "_b", "_b": "_a"}[slot]
	seen := make(map[string]bool)
	for _, name := range names {
		seen[name] = true
		if strings.HasSuffix(name, other) || strings.Contains(name, other+"-") || strings.Contains(name, "-cow") || strings.HasPrefix(name, "scratch") {
			return fmt.Errorf("the other slot still has a live mapping: %s", name)
		}
	}
	for _, base := range driverPartitions {
		if !seen[base+slot] {
			return fmt.Errorf("live mapping enumeration is missing active partition: %s", base+slot)
		}
	}
	return nil
}

func checkSlotRuntime(slot string) error {
	return checkSlotRuntimeWith(slot, guardSnapshot, liveDMNames)
}

func checkSlotRuntimeWith(slot string, snapshot func() error, live func() ([]string, error)) error {
	if err := snapshot(); err != nil {
		return err
	}
	names, err := live()
	if err != nil {
		return err
	}
	if err = checkInactiveSlotIdle(slot, names); err != nil {
		return err
	}
	return snapshot()
}

// Early eligibility: everything that can be proved before building images.
func checkSlotEligible(super, slot, maps string, runtime func(string) error) error {
	index, err := slotIndex(slot)
	if err != nil {
		return err
	}
	source, err := readLP(super, index)
	if err != nil {
		return err
	}
	if err = checkSlotSource(source, slot); err != nil {
		return err
	}
	for _, base := range driverPartitions {
		if err = checkActiveMapping(source.find(base+slot), maps, base); err != nil {
			return err
		}
	}
	return runtime(slot)
}

// Drop cached blocks so verification reads what the storage device returns.
func dropCache(f *os.File) error {
	if err := f.Sync(); err != nil {
		return err
	}
	info, err := f.Stat()
	if err != nil {
		return err
	}
	if info.Mode()&os.ModeDevice != 0 {
		if _, _, code := syscall.Syscall(syscall.SYS_IOCTL, f.Fd(), 0x1261, 0); code != 0 {
			return fmt.Errorf("cannot flush cached blocks: %w", code)
		}
	}
	return nil
}

func applySlot(super, slot, prepared, approved string, runtime func(string) error) error {
	plan, err := planSlot(super, slot, prepared)
	if err != nil {
		return err
	}
	var description bytes.Buffer
	plan.describe(&description)
	expected, err := os.ReadFile(approved)
	if err != nil {
		return err
	}
	if !bytes.Equal(description.Bytes(), expected) {
		return fmt.Errorf("the verified slot plan changed before writing")
	}
	if err = runtime(slot); err != nil {
		return err
	}
	f, err := os.OpenFile(super, os.O_RDWR, 0)
	if err != nil {
		return err
	}
	defer f.Close()
	for _, base := range driverPartitions {
		image := plan.Images[base]
		input, err := os.Open(image.Path)
		if err != nil {
			return err
		}
		for _, e := range image.Extents {
			section := io.NewSectionReader(input, int64(e.Logical*512), int64(e.Count*512))
			if n, err := io.Copy(io.NewOffsetWriter(f, int64(e.Start*512)), section); err != nil || n != int64(e.Count*512) {
				input.Close()
				return fmt.Errorf("writing %s failed after %d bytes: %v", base, n, err)
			}
		}
		input.Close()
	}
	if err = dropCache(f); err != nil {
		return err
	}
	for _, base := range driverPartitions {
		sum := sha256.New()
		for _, e := range plan.Images[base].Extents {
			if _, err = io.Copy(sum, io.NewSectionReader(f, int64(e.Start*512), int64(e.Count*512))); err != nil {
				return err
			}
		}
		if hex.EncodeToString(sum.Sum(nil)) != plan.Images[base].SHA {
			return fmt.Errorf("readback verification failed: %s", base)
		}
	}
	// Publish the table only after its contents are durable. Each copy is
	// flushed separately so an interruption leaves one consistent copy.
	primary := int64(12288 + uint64(plan.TargetIndex)*plan.Target.Maximum)
	for _, offset := range []int64{primary, primary + int64(plan.Target.SlotCount*plan.Target.Maximum)} {
		if _, err = f.WriteAt(plan.Table, offset); err != nil {
			return err
		}
		if err = dropCache(f); err != nil {
			return err
		}
	}
	return confirmSlot(super, plan)
}

func confirmSlot(super string, plan *slotPlan) error {
	written, err := readLP(super, plan.TargetIndex)
	if err != nil {
		return fmt.Errorf("written logical metadata: %w", err)
	}
	if written.Digest != plan.Target.Digest {
		return fmt.Errorf("written logical metadata differs from its plan")
	}
	source, err := readLP(super, 1-plan.TargetIndex)
	if err != nil {
		return fmt.Errorf("active logical metadata: %w", err)
	}
	if source.Digest != plan.SourceDigest {
		return fmt.Errorf("active logical metadata changed")
	}
	return nil
}
