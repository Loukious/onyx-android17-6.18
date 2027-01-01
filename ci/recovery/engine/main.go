// SPDX-License-Identifier: GPL-2.0-only
package main

import (
	"fmt"
	"os"
	"path/filepath"
)

func exitWith(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	os.Exit(0)
}

func main() {
	if len(os.Args) == 5 && os.Args[1] == "check-layout" {
		if err := checkLayout(os.Args[2], os.Args[3], os.Args[4]); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		return
	}
	if len(os.Args) == 4 && os.Args[1] == "extract" {
		if err := extractPackage(os.Args[2], os.Args[3]); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		return
	}
	if len(os.Args) == 6 && (os.Args[1] == "prepare" || os.Args[1] == "prepare-slot") {
		if err := prepareImages(os.Args[2], os.Args[3], os.Args[4], os.Args[5], os.Args[1] == "prepare-slot"); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		fmt.Println("All six images prepared and verified; no partition has been written")
		return
	}
	if len(os.Args) == 5 && os.Args[1] == "slot-check" {
		exitWith(checkSlotEligible(os.Args[2], os.Args[3], os.Args[4], checkSlotRuntime))
	}
	if len(os.Args) == 5 && os.Args[1] == "slot-plan" {
		plan, err := planSlot(os.Args[2], os.Args[3], os.Args[4])
		if err == nil {
			plan.describe(os.Stdout)
		}
		exitWith(err)
	}
	if len(os.Args) == 6 && os.Args[1] == "slot-apply" {
		exitWith(applySlot(os.Args[2], os.Args[3], os.Args[4], os.Args[5], checkSlotRuntime))
	}
	if len(os.Args) != 6 || os.Args[1] != "check-erofs-roundtrip" {
		fmt.Fprintln(os.Stderr, "usage: onyx-recovery prepare|prepare-slot PACKAGE INPUT OUTPUT WORK\n       onyx-recovery slot-check SUPER SLOT MAPS\n       onyx-recovery slot-plan SUPER SLOT PREPARED\n       onyx-recovery slot-apply SUPER SLOT PREPARED PLAN\n       onyx-recovery check-erofs-roundtrip TOOLS INPUT OUTPUT WORK")
		os.Exit(2)
	}
	tools, input, output, work := os.Args[2], os.Args[3], os.Args[4], os.Args[5]
	err := os.Mkdir(work, 0700)
	if err == nil {
		var tree *imageTree
		tree, err = readEROFS(tools, input, filepath.Join(work, "original"))
		if err == nil {
			err = writeEROFS(tools, tree, output, work)
		}
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Println("EROFS data, metadata, xattrs and hardlinks preserved")
}
