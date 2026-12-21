"""Resolve the default iPhone for local Xcode test scripts."""
import json
import subprocess


def default_iphone():
    output = subprocess.check_output(
        ["xcrun", "simctl", "list", "devices", "available", "--json"], text=True
    )
    candidates = []
    for runtime, devices in json.loads(output)["devices"].items():
        if ".iOS-" not in runtime:
            continue
        version = tuple(int(x) for x in runtime.split(".iOS-")[-1].split("-") if x.isdigit())
        for device in devices:
            if "iPhone" in device.get("deviceTypeIdentifier", device["name"]):
                candidates.append((device["state"] == "Booted", version, device["udid"]))
    if not candidates:
        raise SystemExit("未找到可用的 iPhone 模拟器，请先在 Xcode 安装 iOS 模拟器。")
    return max(candidates, key=lambda item: item[:2])[2]
