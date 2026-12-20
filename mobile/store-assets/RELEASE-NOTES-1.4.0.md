# Invoyq 1.4.0 — Release Notes

Written for: store listing readers (App Store "What's New" / Google Play "What's new") and your own release page.

---

## App Store / Play Store — What's New (short, under 500 characters)

```
• A fresh new look: new type, icons and colours. Everything is still where you left it
• Extract with AI now marks every field it filled, and flags "Check this" where it had to guess, like a missing price
• Low stock badges show which products are running out
• Invoices load faster-looking, with clearer empty and loading screens
• Fixed the dashboard sometimes spinning forever when you open the app
• Small fixes and polish
```

---

## Full release notes

### What's new

**A fresh new look**
Invoyq has a cleaner, easier-to-read design: a new typeface, new icons, softer cards and clearer colours on every main screen (Dashboard, Invoices, New Invoice, Products and Settings). Nothing has moved. Your tabs, buttons, the + button and the invoice steps are all where they were.

**Know what the AI filled in, and what to check**
After you use **Extract with AI**, every field it filled now shows a small **AI** label. If the AI had to guess, for example the chat didn't include a price for an item or named a currency Invoyq doesn't support, that field is marked **Check this** with a short note saying what to look at. A banner at the top tells you how many fields need your check. The marks go away as soon as you edit a field.

**See low stock at a glance**
Products with 10 or fewer units left now show a **Low stock** badge, so you know what to restock before you run out.

### Improvements

- **Invoices:** placeholders shaped like your invoice cards while the list loads, a clearer search hint ("Search by client or invoice number"), and a friendlier empty screen that points you to Extract with AI.
- **Dashboard:** bolder Total Revenue and Total Expenses cards.
- **Settings:** clearer rows, and the version number at the bottom is now correct.

### Fixes

- Fixed the dashboard sometimes spinning without loading when you open the app after a while away.
- If your sign-in has expired and can't be renewed, the app now takes you to the login screen instead of showing an empty dashboard.

---

## Notes for you (not for publishing)

- **Needs a new store build.** 1.4.0 adds a native module (`expo-font`, for Plus Jakarta Sans) and `runtimeVersion` follows the app version, so no OTA reaches 1.3.x binaries and 1.3.x can't run this code.
- **If 1.3.0 never reached the stores,** this release also brings its changes, which these notes don't mention: Settings → **Rate InvoyQ**, the in-app review prompt after the 3rd invoice, the **Tips by email** switch, the Pro badge and Pro usage card, and Android's R8 shrinking. Add a line or two for those if so.
- **Screenshots** are in `screenshots/`:
  - `iphone-6.3-1206x2622/`: App Store 6.3" display (iPhone 17 simulator, light mode).
  - `android-1080x1920/`: Play Store phone screenshots. Made from the same iPhone captures, scaled into 9:16 with the app background colour at the sides, because Play allows at most 2:1 and the iPhone shots are taller. They show the iOS status bar; replace them with captures from an Android build if you'd rather show Android.
- The screenshots use the local seed account with made-up businesses. The client in shots 06 and 07 has placeholder contact details (`accounts@lumenholdings.example`, `+234 800 000 0000`).
- The low-stock rule (1–10 units) matches the app's existing Low Stock filter. The web dashboard's low-stock count uses 1–9, so the two can differ by products with exactly 10 units.
- Hidden in this build: the offline banner and "Saved on this phone" badge (`FEATURES.offlineQueue = false`). Don't mention offline saving until the offline queue ships.
- The live offline banner still says changes "will sync when you reconnect", which the app doesn't do yet. It is not mentioned here.
