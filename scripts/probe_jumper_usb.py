import usb.core

print("pyusb import ok")
devs = list(usb.core.find(find_all=True, idVendor=0x0483, idProduct=0x5740))
print("devices", len(devs))

for dev in devs:
    print("bus/address", getattr(dev, "bus", None), getattr(dev, "address", None))
    for attr in ("manufacturer", "product", "serial_number"):
        try:
            print(attr, getattr(dev, attr))
        except Exception as exc:
            print(attr, "ERR", repr(exc))

    try:
        for cfg in dev:
            print("config", cfg.bConfigurationValue)
            for intf in cfg:
                print(
                    " intf",
                    intf.bInterfaceNumber,
                    intf.bAlternateSetting,
                    hex(intf.bInterfaceClass),
                    hex(intf.bInterfaceSubClass),
                    hex(intf.bInterfaceProtocol),
                )
                for ep in intf:
                    print(
                        "  ep",
                        hex(ep.bEndpointAddress),
                        "attr",
                        hex(ep.bmAttributes),
                        "max",
                        ep.wMaxPacketSize,
                    )
    except Exception as exc:
        print("descriptor ERR", repr(exc))
