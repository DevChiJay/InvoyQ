# Next native release (1.3.0): to do

None of these can ship as an OTA. Each one changes the native build, so do them together in the next release that needs a new store build, then test a `preview` build on both platforms before submitting.

## 1. Reset the runtime version
- [x] Done in source for 1.3.0 (see section 5). In `app.config.ts`, change `runtimeVersion: "1.2.0"` back to `{ policy: "appVersion" }` (or a new string). It was pinned only so one OTA reaches 1.2.0 and 1.2.1. Leaving the pin on a native change would send updates to builds that can't run them.

## 2. iOS: build with Xcode 27 / iOS 27 SDK (deadline April 2027)
App Store Connect warning ITMS-90725 on 1.2.1: built with the iOS 26.0 SDK. From April 2027, uploads must use the iOS 27 SDK (Xcode 27+). Builds already in the store keep working.
- [ ] In `eas.json`, add `"image": "latest"` (or a named Xcode 27 image) under `build.production.ios`, and under `preview` too.
- [ ] Confirm `plugins/withPodsDeploymentTarget` handles every pod (Xcode 27 rejects pod targets below iOS 15).

## 3. Android: turn on R8 (Play "DEX code optimization", obfuscation 1%)
- [x] `expo-build-properties` installed and in `plugins` with `android: { enableMinifyInReleaseBuilds: true, enableShrinkResourcesInReleaseBuilds: true }` (1.3.0).
- [ ] Release-build test of anything reached indirectly through reflection: Google sign-in, image picker, PDF print and share, date picker, secure storage. Add ProGuard rules where something breaks.
- [ ] Check Play Console shows no "missing deobfuscation file" warning on the 1.3.0 bundle (the app bundle carries `mapping.txt`, so Play should pick it up; upload it by hand only if the warning appears).

## 4. Android: mark hardware features optional (Play device-availability warning)
Play filters out devices without these features. Android adds both requirements on its own:
- `android.hardware.screen.portrait`: comes from `orientation: "portrait"`.
- `android.hardware.wifi`: comes from NetInfo's `ACCESS_WIFI_STATE` permission.
- [x] `plugins/withOptionalHardwareFeatures.js` (registered in `app.config.ts`, 1.3.0) writes `<uses-feature android:name="android.hardware.screen.portrait" android:required="false" />` and the same for `android.hardware.wifi` into the manifest. Don't edit `android/` by hand; it is generated.
- [ ] Check the Play Console warning clears on the new bundle.

## 5. 1.3.0 contents
- 1.3.0 adds `expo-store-review` (native module) and resets `runtimeVersion`, so this release needs a new store build and no OTA from 1.2.x reaches it (and the 1.2.x runtime can't run this code).
- The review prompt can't be checked from TestFlight (Apple never shows it there) or a sideloaded Android build (Play shows it only for Play-installed builds). It needs no keys or EAS variables. Store builds show it after the 3rd invoice created in the app, as the OS allows.
- `npx expo-doctor` (not caused by 1.3.0) flags the missing peer `expo-font` (needed by `@expo/vector-icons`) and 9 Expo SDK 54 patch bumps (`npx expo install --check`). Fix both in this release's native build.
- The runtime version is already reset in source: `app.config.ts` has `version: "1.3.0"` and `runtimeVersion: { policy: "appVersion" }` (item 1 above is done).
- Push notifications were taken out of the app for 1.3.0 (they needed Firebase, an APNs key and `google-services.json`). Bringing them back later means re-adding `expo-notifications` plus those credentials.
- The App Store id (6761304674) is built into `app.config.ts` and `services/review.ts`; `EXPO_PUBLIC_APP_STORE_ID` only overrides it.
- Nothing has been built or run from this checkout; test a `preview` build on both platforms (create invoices, Settings → Rate InvoyQ opens the store, nothing crashes).
