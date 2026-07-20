import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart'
    show TargetPlatform, defaultTargetPlatform, kIsWeb;

class DefaultFirebaseOptions {
  static FirebaseOptions get currentPlatform {
    if (kIsWeb) {
      throw UnsupportedError(
        'Firebase options are not configured for web.',
      );
    }

    switch (defaultTargetPlatform) {
      case TargetPlatform.android:
        return android;
      case TargetPlatform.iOS:
      case TargetPlatform.macOS:
      case TargetPlatform.windows:
      case TargetPlatform.linux:
      case TargetPlatform.fuchsia:
        throw UnsupportedError(
          'Firebase options are not configured for this platform.',
        );
    }
  }

  static const FirebaseOptions android = FirebaseOptions(
    apiKey: 'AIzaSyCTXWdxv-O8RwVPzG5ml6mGW1kzLUKtFEE',
    appId: '1:483575764492:android:0e4d971be441a493990029',
    messagingSenderId: '483575764492',
    projectId: 'remote-sd-desktop',
    databaseURL: 'https://remote-sd-desktop-default-rtdb.asia-southeast1.firebasedatabase.app',
    storageBucket: 'remote-sd-desktop.firebasestorage.app',
  );
}
