The silver-and-red starfighter is original generated artwork selected for Thunder Force IV Recomp. The original full-resolution image is source.png. The platform icons remove the surrounding black matte. The small sizes emphasize the fighter silhouette.

On recent macOS releases, Finder uses the Starfighter named asset to apply its mask once. Older releases use the multi-resolution ICNS. To regenerate the compiled catalog with Xcode, run:

    xcrun actool macos/Starfighter.icon --platform macosx --target-device mac --minimum-deployment-target 13.0 --app-icon Starfighter --compile macos --output-partial-info-plist /tmp/Starfighter-icon-info.plist

Keep Assets.car and the hand-sized ThunderForceIV.icns. The extra Starfighter.icns emitted by actool is unused.
