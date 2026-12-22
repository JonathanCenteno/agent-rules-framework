---
name: verify-on-screen
description: Prove any interface change works on screen before calling it done - start the app, check it is healthy, walk every changed area like a person at three widths, collect screenshots and a tested link. Use before reporting any interface change as finished.
---

# Verify on screen

"Look, it opens" is not proof. Prove each point of the request on screen.

## 1. Health
Start the app. No console errors, no failed requests, the first screen renders. If not, fix that first.

## 2. Walk
For each point I asked for:
- Enter from the menu, as a person would, not by typing an address.
- Check at 1440, 1024 and 390 wide: nothing cut, overflowing or overlapping.
- Check the states that apply: success, cancel, error, empty, one item, many items, and that the change survives leaving and coming back.
- Check that nothing that was there before has disappeared.

## 3. Proof
One screenshot per point, at the width where it matters most. Then open the link you will hand over, fresh, and confirm it loads. Write down what you checked and what you could not check.
