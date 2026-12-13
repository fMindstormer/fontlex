#!/usr/bin/env python3
"""Measure test.html in the system's WebKit, the one Safari uses, and check
the expected widths with Core Text. macOS only; needs pyobjc-framework-WebKit
and pyobjc-framework-CoreText.

    python engines/webkit-measure/check.py [--shot safari-webkit.png]

Loads the page in an offscreen WKWebView (demo/check_webkit.py's helper),
prints each line's width beside the width HarfBuzz and Core Text give the
line shaped whole, and exits 1 if WebKit lays a line out at another width.
"""

import argparse
import json
import platform
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))
import test_fontlex as T  # noqa: E402
from check_webkit import Page  # noqa: E402
from AppKit import NSBitmapImageRep, NSPNGFileType  # noqa: E402
from Foundation import NSBundle  # noqa: E402
from WebKit import WKSnapshotConfiguration  # noqa: E402

SIZE, UPEM = 50, 1000


def snapshot(page, path):
    # the page's content, not the whole window
    w, h = page.run("[document.body.scrollWidth + 40, Math.ceil(document.body.getBoundingClientRect().bottom) + 20]")
    conf = WKSnapshotConfiguration.alloc().init()
    conf.setRect_(((0, 0), (min(w, 1100), min(h, 1400))))
    done = {}
    page.view.takeSnapshotWithConfiguration_completionHandler_(conf, lambda img, e: done.update(img=img, e=e))
    while not done:
        page.spin(0.02)
    if done["e"]:
        raise RuntimeError(f"snapshot failed: {done['e']}")
    rep = NSBitmapImageRep.imageRepWithData_(done["img"].TIFFRepresentation())
    rep.representationUsingType_properties_(NSPNGFileType, {}).writeToFile_atomically_(str(path), True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", help="save a snapshot of the page here (PNG)")
    args = ap.parse_args()

    ct = T.CoreText((HERE / "measure-test.ttf").read_bytes())
    webkit = NSBundle.bundleWithIdentifier_("com.apple.WebKit")
    print(f"macOS {platform.mac_ver()[0]}, WebKit {webkit.objectForInfoDictionaryKey_('CFBundleVersion')}")

    page = Page(HERE / "test.html")
    rows = json.loads(page.run("JSON.stringify(measure())"))
    print(page.run("navigator.userAgent"))
    failed = 0
    for r in rows:
        coretext = ct.shape(r["text"])[1] * SIZE / UPEM
        ok = abs(r["width"] - r["expected"]) < 0.5
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {r['mode']:8} {r['text']:6} width {r['width']:g}, expected {r['expected']:g}"
              f" (HarfBuzz; Core Text {coretext:g}), pieces shaped alone {r['summed']:g}")
        if abs(coretext - r["expected"]) > 0.01:
            print(f"     Core Text and HarfBuzz disagree on {r['text']!r}")
            failed += 1
    if args.shot:
        page.run("window.scrollTo(0, 0); 1")
        page.spin(0.3)
        snapshot(page, Path(args.shot))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
