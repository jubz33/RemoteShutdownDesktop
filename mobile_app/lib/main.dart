import 'dart:async';
import 'dart:convert';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_database/firebase_database.dart';
import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:image_picker/image_picker.dart';
import 'package:google_mlkit_barcode_scanning/google_mlkit_barcode_scanning.dart'
    as mlkit;
import 'package:shared_preferences/shared_preferences.dart';

import 'firebase_options.dart';
import 'services/notification_service.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  try {
    await Firebase.initializeApp(
      options: DefaultFirebaseOptions.currentPlatform,
    );
  } catch (e) {
    debugPrint("Firebase initialization skipped: $e");
  }

  await NotificationService.initialize();
  runApp(const MyApp());
}

final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();

final DatabaseReference databaseRoot = FirebaseDatabase.instanceFor(
  app: Firebase.app(),
  databaseURL:
      "https://remote-sd-desktop-default-rtdb.asia-southeast1.firebasedatabase.app",
).ref();

const Color _backgroundColor = Color(0xFF111315);
const Color _surfaceColor = Color(0xFF181A1D);
const Color _surfaceAltColor = Color(0xFF202327);
const Color _borderColor = Color(0xFF2B2F34);
const Color _primaryColor = Color(0xFF1D4ED8);
const Color _successColor = Color(0xFF166534);
const Color _warningColor = Color(0xFF92400E);
const Color _dangerColor = Color(0xFF991B1B);
const Color _mutedTextColor = Color(0xFFA1A1AA);

class MyApp extends StatefulWidget {
  const MyApp({super.key});

  @override
  State<MyApp> createState() => _MyAppState();
}

class _MyAppState extends State<MyApp> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    NotificationService.onNotificationTap = stopStartupAlarm;
    loadPairedDevice();
  }

  StreamSubscription<DatabaseEvent>? firebaseDeviceSubscription;
  Timer? firebaseStartupTimeout;
  Timer? startupAlarmDelay;
  Timer? startupAlarmRepeater;
  DatabaseReference? firebaseDeviceRef;

  String statusText = "Waiting for connection...";
  String deviceId = "";
  String deviceName = "";
  String token = "";
  String? lastStartupAlertSentAt;
  bool firebaseDesktopConnected = false;

  Future<void> savePairedDevice() async {
    final prefs = await SharedPreferences.getInstance();

    await prefs.setString("deviceId", deviceId);
    await prefs.setString("deviceName", deviceName);
    await prefs.setString("token", token);

    setState(() {
      statusText = "Device saved successfully";
    });
  }

  Future<void> loadPairedDevice() async {
    final prefs = await SharedPreferences.getInstance();

    final savedDeviceId = prefs.getString("deviceId");
    final savedDeviceName = prefs.getString("deviceName");
    final savedToken = prefs.getString("token");

    if (savedToken != null && savedDeviceId != null) {
      setState(() {
        deviceId = savedDeviceId.toUpperCase();
        deviceName = savedDeviceName ?? savedDeviceId.toUpperCase();
        token = savedToken;
        statusText = "Firebase Relay Mode Active";
      });

      connectToFirebaseRelay();
    }
  }

  Future<void> connectToFirebaseRelay({bool markPaired = false}) async {
    if (deviceId.isEmpty || token.isEmpty) {
      setState(() {
        statusText = "Firebase relay needs device name and token";
      });
      return;
    }

    try {
      await firebaseDeviceSubscription?.cancel();
      firebaseStartupTimeout?.cancel();
      firebaseDesktopConnected = false;
      firebaseDeviceRef = databaseRoot.child("devices/$deviceId");

      debugPrint(
        "Firebase listener starting: device_id=$deviceId path=devices/$deviceId",
      );

      setState(() {
        statusText = "Waiting for Firebase startup alert";
      });

      firebaseStartupTimeout = Timer(const Duration(seconds: 8), () {
        if (!firebaseDesktopConnected && mounted) {
          setState(() {
            statusText =
                "Firebase connected, but no desktop data for $deviceId";
          });
        }
      });

      firebaseDeviceSubscription = firebaseDeviceRef!.onValue.listen(
        (event) {
          handleFirebaseDeviceSnapshot(event.snapshot, source: "listener");
        },
        onError: (error) {
          debugPrint(
            "Firebase relay listener error: device_id=$deviceId path=devices/$deviceId error=$error",
          );
          setState(() {
            statusText = "Firebase relay error: $error";
          });
        },
      );

      await readFirebaseDeviceOnce();
      await writeFirebaseMobileHeartbeat();

      if (markPaired) {
        await sendFirebaseCommand("paired");
      }
    } catch (e) {
      setState(() {
        statusText = "Firebase relay unavailable: $e";
      });
    }
  }

  void sendPairedCommand() {
    sendFirebaseCommand("paired");
  }

  void sendUnpairedCommand() {
    sendFirebaseCommand("unpaired");
  }

  void handleFirebaseDeviceSnapshot(
    DataSnapshot snapshot, {
    required String source,
  }) {
    final value = snapshot.value;
    final snapshotPath = "devices/$deviceId";

    debugPrint(
      "Firebase $source event: device_id=$deviceId snapshot_path=$snapshotPath snapshot_key=${snapshot.key}",
    );
    debugPrint("Firebase full snapshot received: $value");

    if (value == null) {
      debugPrint("Firebase snapshot is null at $snapshotPath");

      setState(() {
        firebaseDesktopConnected = false;
        statusText = "No Firebase data found for device $deviceId";
      });
      return;
    }

    if (value is! Map) {
      debugPrint(
        "Firebase listener ignored non-map value at $snapshotPath: $value",
      );
      setState(() {
        firebaseDesktopConnected = false;
        statusText = "Invalid Firebase data for device $deviceId";
      });
      return;
    }

    final data = Map<Object?, Object?>.from(value);
    final startupAlert = data["startup_alert"];
    final relayStatus = data["status"]?.toString();
    final message = data["last_message"]?.toString();
    final isActive = startupAlert is Map && startupAlert["active"] == true;
    final relayStatusLower = relayStatus?.toLowerCase();
    final isDisconnectedStatus =
        relayStatusLower == "offline" ||
        relayStatusLower == "disconnected" ||
        relayStatusLower == "unpaired";
    final hasDesktopData =
        startupAlert != null ||
        relayStatus != null ||
        message != null ||
        data["updated_at"] != null;

    debugPrint("Firebase startup_alert received: $startupAlert");
    debugPrint("Firebase startup_alert.active received: $isActive");
    debugPrint("Firebase relay status received: $relayStatus");

    if (isActive) {
      final alert = Map<Object?, Object?>.from(startupAlert);
      final alertKey = alert["sent_at"]?.toString() ?? "active";

      firebaseStartupTimeout?.cancel();

      setState(() {
        firebaseDesktopConnected = true;
        statusText = "Computer turned ON";
      });

      if (alertKey != lastStartupAlertSentAt) {
        lastStartupAlertSentAt = alertKey;
        showStartupDialog();
        scheduleStartupAlarm();
      }

      return;
    }

    if (relayStatus == "online") {
      firebaseStartupTimeout?.cancel();

      setState(() {
        firebaseDesktopConnected = true;
        statusText = "Desktop online via Firebase";
      });
      return;
    }

    if (relayStatusLower == "auth_error") {
      setState(() {
        firebaseDesktopConnected = false;
        statusText = "Pairing token changed. Scan the desktop QR code again.";
      });
      return;
    }

    if (isDisconnectedStatus) {
      setState(() {
        firebaseDesktopConnected = false;
        statusText = message ?? "Desktop disconnected";
      });
      return;
    }

    if (hasDesktopData) {
      firebaseStartupTimeout?.cancel();

      setState(() {
        firebaseDesktopConnected = true;
        statusText = message ?? "Firebase status: $relayStatus";
      });
    }
  }

  Future<void> readFirebaseDeviceOnce() async {
    try {
      final snapshot = await firebaseDeviceRef!.get();
      handleFirebaseDeviceSnapshot(snapshot, source: "initial read");
    } catch (e) {
      debugPrint(
        "Firebase initial read error: device_id=$deviceId path=devices/$deviceId error=$e",
      );
      setState(() {
        statusText = "Firebase read failed: $e";
      });
    }
  }

  Future<void> writeFirebaseMobileHeartbeat() async {
    try {
      await firebaseDeviceRef!.child("mobile_heartbeat").set({
        "connected": true,
        "mode": "firebaseRelay",
        "sent_at": ServerValue.timestamp,
      });

      debugPrint("Firebase mobile heartbeat written for device_id=$deviceId");
    } catch (e) {
      debugPrint(
        "Firebase mobile heartbeat write error: device_id=$deviceId path=devices/$deviceId/mobile_heartbeat error=$e",
      );
      setState(() {
        statusText = "Firebase write failed: $e";
      });
    }
  }

  Future<void> sendFirebaseCommand(String command) async {
    if (deviceId.isEmpty || token.isEmpty) {
      setState(() {
        statusText = "Firebase relay needs device name and token";
      });
      return;
    }

    try {
      final commandRef = databaseRoot.child("devices/$deviceId/command");
      final commandId = DateTime.now().millisecondsSinceEpoch.toString();

      debugPrint(
        "Sending Firebase command: device_id=$deviceId command=$command command_id=$commandId",
      );

      await commandRef.set({
        "command": command,
        "token": token,
        "command_id": commandId,
        "sent_at": ServerValue.timestamp,
      });

      setState(() {
        statusText = "Command sent through Firebase";
      });
    } catch (e) {
      debugPrint("Firebase command error: $e");
      setState(() {
        statusText = "Firebase command error: $e";
      });
    }
  }

  Future<void> connectAfterQrData(
    Map<String, dynamic> data,
    String statusPrefix,
  ) async {
    final scannedDeviceId = data["device_id"];
    final scannedDeviceName = data["device_name"] ?? data["device_id"];
    final scannedToken = data["token"];

    if (scannedToken == null || scannedDeviceId == null) {
      setState(() {
        statusText = "QR missing Firebase device name or token";
      });
      return;
    }

    await firebaseDeviceSubscription?.cancel();
    firebaseStartupTimeout?.cancel();
    stopStartupAlarm();

    setState(() {
      firebaseDesktopConnected = false;
      firebaseDeviceRef = null;
      lastStartupAlertSentAt = null;
      deviceId = scannedDeviceId.toString().toUpperCase();
      deviceName = scannedDeviceName.toString();
      token = scannedToken.toString();
      statusText = "$statusPrefix Firebase Relay Mode Active";
    });

    await savePairedDevice();
    await connectToFirebaseRelay(markPaired: true);
  }

  Future<void> scanQrFromGallery() async {
    try {
      final picker = ImagePicker();
      final pickedFile = await picker.pickImage(source: ImageSource.gallery);

      if (pickedFile == null) {
        setState(() {
          statusText = "No image selected";
        });
        return;
      }

      final inputImage = mlkit.InputImage.fromFilePath(pickedFile.path);
      final barcodeScanner = mlkit.BarcodeScanner();
      final barcodes = await barcodeScanner.processImage(inputImage);

      await barcodeScanner.close();

      if (barcodes.isEmpty) {
        setState(() {
          statusText = "No QR code found in image";
        });
        return;
      }

      final qrValue = barcodes.first.rawValue;

      if (qrValue == null) {
        setState(() {
          statusText = "QR code is empty";
        });
        return;
      }

      final data = Map<String, dynamic>.from(jsonDecode(qrValue));
      await connectAfterQrData(data, "QR from gallery scanned.");
    } catch (e) {
      setState(() {
        statusText = "Gallery scan error: $e";
      });
    }
  }

  Future<void> sendAllowCommand() async {
    stopStartupAlarm();
    await sendFirebaseCommand("authorize");
  }

  Future<void> sendShutdownCommand() async {
    stopStartupAlarm();
    await sendFirebaseCommand("shutdown");
  }

  void scheduleStartupAlarm() {
    stopStartupAlarm();
    NotificationService.showStartupNotification();
    startupAlarmDelay = Timer(const Duration(seconds: 10), () {
      NotificationService.showStartupAlarm();
      startupAlarmRepeater = Timer.periodic(
        const Duration(seconds: 5),
        (_) => NotificationService.showStartupAlarm(),
      );
    });
  }

  void stopStartupAlarm() {
    startupAlarmDelay?.cancel();
    startupAlarmDelay = null;
    startupAlarmRepeater?.cancel();
    startupAlarmRepeater = null;
    NotificationService.cancelStartupAlarm();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        (startupAlarmDelay != null || startupAlarmRepeater != null)) {
      stopStartupAlarm();
    }
  }

  void showStartupDialog() {
    final dialogContext = navigatorKey.currentContext;

    if (dialogContext == null) return;

    showDialog(
      context: dialogContext,
      barrierDismissible: false,
      builder: (context) {
        return AlertDialog(
          title: const Text("Computer Turned ON"),
          content: const Text("Do you want to allow this computer session?"),
          actions: [
            TextButton(
              onPressed: () {
                Navigator.pop(context);
                sendAllowCommand();
              },
              child: const Text("Authorize"),
            ),
            TextButton(
              onPressed: () {
                Navigator.pop(context);
                sendShutdownCommand();
              },
              child: const Text("Shutdown"),
            ),
          ],
        );
      },
    );
  }

  Future<void> resetPairing() async {
    final prefs = await SharedPreferences.getInstance();

    sendUnpairedCommand();
    await Future.delayed(const Duration(milliseconds: 150));

    await prefs.remove("deviceId");
    await prefs.remove("deviceName");
    await prefs.remove("token");

    await firebaseDeviceSubscription?.cancel();
    firebaseStartupTimeout?.cancel();

    setState(() {
      deviceId = "";
      deviceName = "";
      token = "";
      firebaseDesktopConnected = false;
      firebaseDeviceRef = null;
      lastStartupAlertSentAt = null;
      statusText = "Pairing reset";
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    NotificationService.onNotificationTap = null;
    stopStartupAlarm();
    firebaseDeviceSubscription?.cancel();
    firebaseStartupTimeout?.cancel();
    super.dispose();
  }

  String get connectionLabel {
    final status = statusText.toLowerCase();

    if (status.contains("error") ||
        status.contains("failed") ||
        status.contains("missing") ||
        status.contains("unavailable")) {
      return "Error";
    }

    if (status.contains("waiting") ||
        status.contains("no firebase data") ||
        status.contains("needs device")) {
      return "Waiting";
    }

    if (firebaseDesktopConnected ||
        status.contains("online") ||
        status.contains("computer turned on") ||
        status.contains("command sent") ||
        status.contains("active")) {
      return "Connected";
    }

    if (deviceId.isEmpty || token.isEmpty) {
      return "Disconnected";
    }

    return "Waiting";
  }

  Color get connectionColor {
    switch (connectionLabel) {
      case "Connected":
        return _successColor;
      case "Waiting":
        return _warningColor;
      case "Error":
        return _dangerColor;
      default:
        return _mutedTextColor;
    }
  }

  IconData get connectionIcon {
    switch (connectionLabel) {
      case "Connected":
        return Icons.check_circle_rounded;
      case "Waiting":
        return Icons.hourglass_top_rounded;
      case "Error":
        return Icons.error_rounded;
      default:
        return Icons.cloud_off_rounded;
    }
  }

  String get displayStatusMessage {
    final status = statusText.toLowerCase();

    if (deviceId.isEmpty || token.isEmpty) {
      return "Scan the desktop QR code to pair this phone.";
    }

    if (status.contains("computer turned on") ||
        status.contains("desktop online")) {
      return "Desktop is online and ready.";
    }

    if (status.contains("authorized")) {
      return "Desktop session has been authorized.";
    }

    if (status.contains("shutdown")) {
      return "Shutdown command was sent to the desktop.";
    }

    if (status.contains("command sent")) {
      return "Command sent. Waiting for desktop response.";
    }

    switch (connectionLabel) {
      case "Connected":
        return "Desktop is ready for remote commands.";
      case "Waiting":
        return "Waiting for the desktop app to come online.";
      case "Error":
        return statusText;
      default:
        return "No desktop is currently paired.";
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      navigatorKey: navigatorKey,
      title: "Remote Shutdown App",
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        scaffoldBackgroundColor: _backgroundColor,
        colorScheme: const ColorScheme.dark(
          primary: _primaryColor,
          secondary: _primaryColor,
          surface: _surfaceColor,
          error: _dangerColor,
        ),
        fontFamily: "Roboto",
      ),
      home: Scaffold(
        backgroundColor: _backgroundColor,
        body: SingleChildScrollView(
          child: SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 520),
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(18, 18, 18, 28),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: const [
                                Text(
                                  "Remote Shutdown",
                                  style: TextStyle(
                                    fontSize: 28,
                                    fontWeight: FontWeight.w800,
                                    letterSpacing: 0,
                                  ),
                                ),
                                SizedBox(height: 6),
                                Text(
                                  "Desktop control panel",
                                  style: TextStyle(
                                    color: _mutedTextColor,
                                    fontSize: 14,
                                    height: 1.35,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 12),
                          ConnectionBadge(
                            label: connectionLabel,
                            color: connectionColor,
                          ),
                        ],
                      ),
                      const SizedBox(height: 20),
                      StatusCard(
                        icon: connectionIcon,
                        color: connectionColor,
                        label: connectionLabel,
                        message: displayStatusMessage,
                      ),
                      if (firebaseDesktopConnected) ...[
                        const SizedBox(height: 14),
                        SectionCard(
                          title: "Actions",
                          icon: Icons.power_settings_new_rounded,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              ActionButton(
                                label: "Authorize Session",
                                icon: Icons.verified_user_rounded,
                                onPressed: () {
                                  sendAllowCommand();
                                },
                                backgroundColor: _successColor,
                              ),
                              const SizedBox(height: 10),
                              ActionButton(
                                label: "Shutdown Desktop",
                                icon: Icons.power_settings_new_rounded,
                                onPressed: () {
                                  sendShutdownCommand();
                                },
                                backgroundColor: _dangerColor,
                              ),
                            ],
                          ),
                        ),
                      ],
                      const SizedBox(height: 14),
                      SectionCard(
                        title: "Pairing",
                        icon: Icons.qr_code_scanner_rounded,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (!firebaseDesktopConnected) ...[
                              ActionButton(
                                label: "Scan QR Code",
                                icon: Icons.qr_code_scanner_rounded,
                                onPressed: () async {
                                  final result = await navigatorKey
                                      .currentState!
                                      .push(
                                        MaterialPageRoute(
                                          builder: (context) =>
                                              const QRScannerPage(),
                                        ),
                                      );

                                  if (result != null) {
                                    final data = jsonDecode(result);
                                    await connectAfterQrData(
                                      Map<String, dynamic>.from(data),
                                      "QR scanned.",
                                    );
                                  }
                                },
                                backgroundColor: _primaryColor,
                              ),
                              const SizedBox(height: 10),
                              ActionButton(
                                label: "Scan from Gallery",
                                icon: Icons.photo_library_rounded,
                                onPressed: scanQrFromGallery,
                                backgroundColor: _surfaceAltColor,
                                borderColor: _borderColor,
                              ),
                            ],
                            if (deviceId.isNotEmpty || token.isNotEmpty) ...[
                              if (!firebaseDesktopConnected)
                                const SizedBox(height: 10),
                              ActionButton(
                                label: "Reset Pairing",
                                icon: Icons.link_off_rounded,
                                onPressed: resetPairing,
                                backgroundColor: Colors.transparent,
                                foregroundColor: _warningColor,
                                borderColor: _warningColor,
                              ),
                            ],
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class StatusCard extends StatelessWidget {
  const StatusCard({
    super.key,
    required this.icon,
    required this.color,
    required this.label,
    required this.message,
  });

  final IconData icon;
  final Color color;
  final String label;
  final String message;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: _surfaceColor,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: _borderColor),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.18),
            blurRadius: 18,
            offset: const Offset(0, 10),
          ),
        ],
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 48,
            height: 48,
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.16),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Icon(icon, color: color, size: 28),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  label,
                  style: TextStyle(
                    color: color,
                    fontSize: 13,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 0,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  message,
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 17,
                    fontWeight: FontWeight.w700,
                    height: 1.3,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class SectionCard extends StatelessWidget {
  const SectionCard({
    super.key,
    required this.title,
    required this.icon,
    required this.child,
  });

  final String title;
  final IconData icon;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: _surfaceColor,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: _borderColor),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, color: _primaryColor, size: 20),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  title,
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 0,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          child,
        ],
      ),
    );
  }
}

class ActionButton extends StatelessWidget {
  const ActionButton({
    super.key,
    required this.label,
    required this.icon,
    required this.onPressed,
    required this.backgroundColor,
    this.foregroundColor = Colors.white,
    this.borderColor,
  });

  final String label;
  final IconData icon;
  final VoidCallback onPressed;
  final Color backgroundColor;
  final Color foregroundColor;
  final Color? borderColor;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 52,
      child: ElevatedButton.icon(
        onPressed: onPressed,
        icon: Icon(icon, size: 20),
        label: Text(label),
        style: ElevatedButton.styleFrom(
          backgroundColor: backgroundColor,
          foregroundColor: foregroundColor,
          elevation: backgroundColor == Colors.transparent ? 0 : 4,
          shadowColor: backgroundColor.withValues(alpha: 0.28),
          textStyle: const TextStyle(
            fontSize: 15,
            fontWeight: FontWeight.w800,
            letterSpacing: 0,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
            side: BorderSide(color: borderColor ?? Colors.transparent),
          ),
        ),
      ),
    );
  }
}

class ConnectionBadge extends StatelessWidget {
  const ConnectionBadge({super.key, required this.label, required this.color});

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.55)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
          const SizedBox(width: 7),
          Text(
            label,
            style: TextStyle(
              color: color,
              fontSize: 12,
              fontWeight: FontWeight.w800,
              letterSpacing: 0,
            ),
          ),
        ],
      ),
    );
  }
}

class QRScannerPage extends StatefulWidget {
  const QRScannerPage({super.key});

  @override
  State<QRScannerPage> createState() => _QRScannerPageState();
}

class _QRScannerPageState extends State<QRScannerPage> {
  bool scanned = false;
  final MobileScannerController controller = MobileScannerController();

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void handleDetect(BarcodeCapture capture) {
    if (scanned) return;

    final barcodes = capture.barcodes;

    for (final barcode in barcodes) {
      final code = barcode.rawValue;

      if (code != null && code.isNotEmpty) {
        scanned = true;
        controller.stop();

        Navigator.of(context).pop(code);
        break;
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("Scan QR Code")),
      body: MobileScanner(controller: controller, onDetect: handleDetect),
    );
  }
}
