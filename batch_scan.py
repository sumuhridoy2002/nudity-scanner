"""Batch-scan every image in a folder using the Nudity Scanner models.

Usage:
    python batch_scan.py <folder>
    python batch_scan.py <folder> --csv results.csv

This is the tool to use for testing the scanner against a local test set:
drop the images you want to evaluate into a folder, then point this script
at it. Per-image scores and the final moderation status are printed, and an
optional CSV report can be written for later analysis.
"""

import argparse
import csv
import sys
from pathlib import Path

from scan import (
    classify_detections,
    make_decision,
    percentage,
    scan_image,
)

from nudenet import NudeDetector

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".jfif", ".bmp"}


def find_images(folder):
    """Return all supported image files in a folder (sorted by name)."""
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def main():
    parser = argparse.ArgumentParser(
        description="Scan a folder of images for NSFW / nudity content."
    )
    parser.add_argument("folder", type=Path, help="Folder containing images to scan")
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help="Optional path to save the results as a CSV report",
    )
    args = parser.parse_args()

    if not args.folder.is_dir():
        print(f"ERROR: Folder not found: {args.folder}")
        return 1

    images = find_images(args.folder)

    if not images:
        print(f"ERROR: No images found in: {args.folder}")
        return 1

    print(f"\nFound {len(images)} image(s) in: {args.folder}")
    print("Loading models...")

    try:
        detector = NudeDetector()
    except Exception as error:
        print(f"[ERROR] NudeNet: {error}")
        return 1

    print("[OK] NudeNet loaded\n")

    rows = []
    counts = {"REJECT": 0, "MANUAL REVIEW": 0, "POSSIBLY SAFE": 0, "ERROR": 0}

    print(f"{'IMAGE':<28} {'NSFW':>8} {'HIGH':>5} {'MOD':>4}  STATUS")
    print("-" * 70)

    for image_path in images:
        try:
            nsfw_score, detections = scan_image(detector, image_path)
            high_risk, moderate_risk = classify_detections(detections)
            decision, status = make_decision(nsfw_score, high_risk, moderate_risk)
            counts[status] += 1

            print(
                f"{image_path.name:<28} "
                f"{percentage(nsfw_score):>8} "
                f"{len(high_risk):>5} "
                f"{len(moderate_risk):>4}  "
                f"{status}"
            )

            rows.append(
                {
                    "image": image_path.name,
                    "nsfw_score": f"{nsfw_score:.4f}",
                    "high_risk": len(high_risk),
                    "moderate": len(moderate_risk),
                    "decision": decision,
                    "status": status,
                }
            )
        except Exception as error:
            counts["ERROR"] += 1
            print(f"{image_path.name:<28} {'--':>8} {'--':>5} {'--':>4}  ERROR: {error}")

    print("-" * 70)
    print(f"\nTotal scanned: {len(images)}")
    for status in ("REJECT", "MANUAL REVIEW", "POSSIBLY SAFE"):
        print(f"  {status:<14}: {counts[status]}")
    if counts["ERROR"]:
        print(f"  {'ERROR':<14}: {counts['ERROR']}")

    if args.csv:
        if not rows:
            print("\n[WARN] No successful scans, CSV report not written.")
            return 1
        try:
            with args.csv.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            print(f"\n[OK] CSV report saved: {args.csv}")
        except OSError as error:
            print(f"[ERROR] Could not write CSV: {error}")
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
