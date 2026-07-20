# RCTNS

RCTNS lets an Android phone monitor and remotely shut down a paired Windows computer through Firebase.

## What you need

- A Windows 10 or Windows 11 computer
- An Android phone
- Internet access on both devices
- The `RCTNSSetup.exe` Windows installer
- The `RCTNS.apk` Android installer

The phone and computer do not need to use the same Wi-Fi network, but both must be able to reach Firebase.

## Install the Windows app

1. Run `RCTNSSetup.exe`.
2. Complete the installer.
3. Allow RCTNS through Windows Firewall if Windows asks.
4. Open **RCTNS** from the Start menu.

RCTNS installs for the current Windows user and creates a startup shortcut so its background listener starts when that user signs in. The app continues running in the system tray when its window is closed or minimized.

## Install the Android app

1. Copy `RCTNS.apk` to the Android phone.
2. Open the APK on the phone.
3. If Android blocks it, allow **Install unknown apps** for the file manager or browser you used.
4. Install and open **RCTNS**.
5. Allow camera and notification permissions when requested.

## Pair the phone and computer

1. Open RCTNS on the Windows computer.
2. Open the pairing screen and display its QR code.
3. On the phone, tap **Scan QR Code**.
4. Scan the QR code shown by the desktop app.
5. Keep both apps open until the phone reports that the desktop is online.

The QR code contains a private pairing token. Do not share screenshots of it.

## Using RCTNS

- Keep the Windows app running in the system tray.
- The phone shows whether the paired computer is online.
- Use **Shutdown Desktop** on the phone to send the shutdown request.
- Use **Reset Pairing** before connecting the phone to a different computer or scanning a newly generated desktop pairing.

## Connection troubleshooting

If the desktop is online but the phone stays on **Waiting**:

1. Confirm that the phone can browse the internet.
2. Disable any VPN, firewall, ad blocker, or custom DNS temporarily.
3. Try mobile data instead of Wi-Fi.
4. Reconnect the phone to Wi-Fi and pair again.
5. If the Wi-Fi DNS cannot reach Firebase, set the network DNS to `8.8.8.8` and `1.1.1.1`.

On older MIUI devices, DNS can usually be changed under **Settings > Wi-Fi > connected network > IP settings > Static**. Preserve the existing IP address, gateway, and network prefix when changing only the DNS values.

Desktop logs are stored at:

```text
%LOCALAPPDATA%\RCTNS\logs\app.log
```

The desktop pairing configuration is stored at:

```text
%LOCALAPPDATA%\RCTNS\config.json
```

## Build from source

### Windows desktop

Install Python, then run:

```powershell
pip install -r requirements.txt
pip install pyinstaller
pyinstaller --clean --noconfirm RCTNS.spec
```

The packaged app is created at:

```text
dist\RCTNS\RCTNS.exe
```

Keep the complete `dist\RCTNS` directory together; the executable requires its `_internal` directory.

To build the installer, install Inno Setup 6, open `RCTNSSetup.iss`, and press `Ctrl+F9`. The script currently writes `RCTNSSetup.exe` to the Windows Desktop.

### Android

Install Flutter and the Android SDK, then run:

```powershell
cd mobile_app
flutter pub get
flutter build apk --release
```

The release APK is created at:

```text
mobile_app\build\app\outputs\flutter-apk\app-release.apk
```

To deploy directly to a connected Android device:

```powershell
flutter run -d <device-id>
```

## Security notes

- Pair only with a computer you control.
- Keep the QR code and pairing token private.
- Do not commit private Firebase credentials or generated configuration files to a public repository.
