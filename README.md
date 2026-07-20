# RCTNS

RCTNS lets an Android phone monitor and remotely shut down a paired Windows computer through Firebase.

## What you need

- A Windows 10 or Windows 11 computer
- An Android phone
- Internet access on both devices
- The `RCTNSSetup.exe` Windows installer
- The `RCTNS.apk` Android installer
- A Firebase project configured for RCTNS

The phone and computer do not need to use the same Wi-Fi network, but both must be able to reach Firebase.

## Set up Firebase

Each independent RCTNS deployment must use its own Firebase project. A prebuilt Android APK is tied to the Firebase project used when it was built.

### 1. Create the project and database

1. Create a project in the [Firebase console](https://console.firebase.google.com/).
2. Open **Build > Realtime Database** and create a database.
3. Copy the database URL. Depending on its region, it resembles `https://PROJECT_ID-default-rtdb.firebaseio.com` or `https://PROJECT_ID-default-rtdb.REGION.firebasedatabase.app`.
4. Configure appropriate [Realtime Database Security Rules](https://firebase.google.com/docs/database/security). Do not leave a production database in unrestricted test mode.

### 2. Configure the Android app

Install the Firebase and FlutterFire command-line tools, sign in, and configure the Android app:

```powershell
npm install -g firebase-tools
firebase login
dart pub global activate flutterfire_cli
cd mobile_app
flutterfire configure
```

Select your Firebase project and the Android platform. This generates the project-specific `lib/firebase_options.dart` and Android configuration. Confirm that the generated Android app uses the package name `com.example.mobile_app`, or change the package name in both Firebase and the Android project before building.

Run `flutterfire configure` again whenever the Firebase project, supported platforms, or Firebase products change. See the official [FlutterFire setup guide](https://firebase.google.com/docs/flutter/setup).

### 3. Configure the Windows desktop app

The desktop currently uses the Firebase Admin SDK and therefore requires a service-account credential. In the Firebase console, open **Project settings > Service accounts**, generate a private key, and store the downloaded JSON file securely outside the repository.

Set these user environment variables, replacing both example values:

```powershell
setx GOOGLE_APPLICATION_CREDENTIALS "C:\secure\path\firebase-service-account.json"
setx RCTNS_FIREBASE_DATABASE_URL "https://YOUR-DATABASE-URL"
```

Sign out of Windows and back in, or restart the terminal and RCTNS, so the new environment variables are available. The Windows package does not embed the service-account JSON file.

Service-account files grant privileged access and must be treated as secrets. Never add one to an installer, APK, source-control repository, chat message, or public download. Review Firebase's [Admin SDK setup and key-security guidance](https://firebase.google.com/docs/admin/setup).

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
- Use a separate Firebase project for each independent deployment.
- Do not distribute or commit the Firebase Admin service-account JSON file.
- `firebase_options.dart` and `google-services.json` identify a Firebase app but are not Admin credentials; database access must still be protected with suitable Firebase rules and authentication.
