const { withAndroidManifest } = require("expo/config-plugins");

// Android adds two hardware requirements on its own, and Play then hides the app from devices
// that lack them (some tablets, Chromebooks, TVs):
// - android.hardware.screen.portrait, from `orientation: "portrait"`;
// - android.hardware.wifi, from NetInfo's ACCESS_WIFI_STATE permission.
// The app works without either, so declare both as not required.
const DEFAULT_FEATURES = [
  "android.hardware.screen.portrait",
  "android.hardware.wifi",
];

/** Returns the manifest with each feature declared `required="false"` (idempotent). */
function markFeaturesOptional(androidManifest, features = DEFAULT_FEATURES) {
  const manifest = androidManifest.manifest;
  const declared = manifest["uses-feature"] ?? [];
  for (const name of features) {
    const existing = declared.find((f) => f.$?.["android:name"] === name);
    if (existing) {
      existing.$["android:required"] = "false";
    } else {
      declared.push({ $: { "android:name": name, "android:required": "false" } });
    }
  }
  manifest["uses-feature"] = declared;
  return androidManifest;
}

const withOptionalHardwareFeatures = (config, options = {}) =>
  withAndroidManifest(config, (cfg) => {
    cfg.modResults = markFeaturesOptional(cfg.modResults, options.features);
    return cfg;
  });

module.exports = withOptionalHardwareFeatures;
module.exports.markFeaturesOptional = markFeaturesOptional;
