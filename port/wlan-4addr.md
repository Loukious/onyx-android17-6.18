# Station 4-address (WDS) mode on WCN7750

The station interface can exchange 4-address frames with an access point that
supports WDS clients, such as OpenWrt or hostapd with `wds_sta=1`. This lets
`wlan0` join a Linux bridge, so containers, virtual machines and wired devices
behind the phone keep their own MAC addresses on the access point's network.

The mode is off by default and changes nothing until it is selected:

```sh
iw dev wlan0 set 4addr on
ip link add br0 type bridge
ip link set wlan0 master br0
```

Android keeps its address on `wlan0`. Once `wlan0` is a bridge port, move the
address and routes to `br0`, or keep the bridge for test traffic only. Remove
`wlan0` from the bridge before switching the mode off.

## Behavior

- cfg80211 owns the setting. A connected station switches without reconnecting;
  otherwise the mode is applied when the access point is authorized, including
  after roaming. A change during roaming returns `EBUSY`.
- The firmware receives `WMI_PEER_USE_4ADDR` for the access point peer. EAPOL
  frames stay in 3-address format, as in mac80211.
- A WDS access point sends each multicast frame to the station in a 4-address
  frame and also to the whole BSS. The driver drops the BSS copy, which would
  duplicate traffic and echo the station's own bridged broadcasts. This matches
  mac80211. Multicast therefore stops if the access point has no WDS support.
- The transmit path selects the access point by index, so frames with foreign
  source addresses need no address table entries. Firmware reports about such
  addresses are ignored on this chip instead of failing an assertion.

Access point (hotspot) support for 4-address clients is not included. Firmware
offloads used in suspend, such as ARP replies, know only the phone's addresses.

## Validation status

Not validated on a device yet. Check unicast, DHCP, ARP and IPv6 multicast in
both directions, reconnection, roaming, multi-link operation, and regular
Wi-Fi with the mode off.
