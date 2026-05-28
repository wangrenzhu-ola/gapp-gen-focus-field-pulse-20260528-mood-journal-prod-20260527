# Launch Image Specification

## App
- Name: 帮助用户用番茄钟保持专注

## Launch Image Requirements
- Dimensions: Follow platform adaptive sizing
- Android: windowBackground drawable or splash screen API
- Content: Centered app icon on themed background
- Background color: Material 3 surface color (light mode default)
- Duration: System default (no artificial delay)

## Design Spec
- Background: Light surface derived from Material 3 seed color
- Centered element: App icon at 128dp
- No text on splash (app name shown in app bar after load)

## Compliance
- Splash matches actual app theme
- No promises of features not present in the app
- Transitions cleanly to home page
