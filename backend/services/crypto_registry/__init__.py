"""
Crypto instrument registry (Slice 1 of the crypto multi-instrument expansion).

Independent of the Elliott Wave scan-state store and of every execution service. It never contacts
MT5 itself: it is fed the result of the existing read-only ``ReadOnlyMT5Port.discover()`` call.
Demo execution is locked off; nothing here places, checks or modifies an order.
"""
