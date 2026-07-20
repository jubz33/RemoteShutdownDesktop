import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

class NotificationService {
  NotificationService._();

  static const int startupAlarmId = 7001;
  static VoidCallback? onNotificationTap;

  static final FlutterLocalNotificationsPlugin _notificationsPlugin =
      FlutterLocalNotificationsPlugin();

  static const AndroidNotificationChannel _androidChannel =
      AndroidNotificationChannel(
        'remote_shutdown_alerts',
        'Remote Shutdown Alerts',
        description: 'Alerts from the remote shutdown desktop app.',
        importance: Importance.high,
      );

  static Future<void> initialize() async {
    const androidSettings = AndroidInitializationSettings(
      '@mipmap/ic_launcher',
    );

    const initializationSettings = InitializationSettings(
      android: androidSettings,
    );

    await _notificationsPlugin.initialize(
      settings: initializationSettings,
      onDidReceiveNotificationResponse: (_) => onNotificationTap?.call(),
    );

    final androidPlugin = _notificationsPlugin
        .resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin
        >();

    await androidPlugin?.createNotificationChannel(_androidChannel);
    await androidPlugin?.requestNotificationsPermission();
  }

  static Future<void> showStartupAlarm() async {
    try {
      const androidDetails = AndroidNotificationDetails(
        'remote_shutdown_alerts',
        'Remote Shutdown Alerts',
        channelDescription: 'Alerts from the remote shutdown desktop app.',
        importance: Importance.max,
        priority: Priority.max,
        category: AndroidNotificationCategory.alarm,
        playSound: true,
        enableVibration: true,
        ongoing: true,
        autoCancel: false,
        onlyAlertOnce: false,
      );

      await _notificationsPlugin.show(
        id: startupAlarmId,
        title: 'Computer Turned ON',
        body: 'Open the app to authorize or shut down the computer.',
        notificationDetails: const NotificationDetails(android: androidDetails),
        payload: 'startup_alert',
      );
    } catch (e) {
      debugPrint('Startup alarm notification error: $e');
    }
  }

  static Future<void> showStartupNotification() async {
    try {
      const androidDetails = AndroidNotificationDetails(
        'remote_shutdown_alerts',
        'Remote Shutdown Alerts',
        channelDescription: 'Alerts from the remote shutdown desktop app.',
        importance: Importance.high,
        priority: Priority.high,
        playSound: true,
        enableVibration: true,
        ongoing: true,
        autoCancel: false,
      );

      await _notificationsPlugin.show(
        id: startupAlarmId,
        title: 'Computer Turned ON',
        body: 'Tap to authorize or shut down the computer.',
        notificationDetails: const NotificationDetails(android: androidDetails),
        payload: 'startup_alert',
      );
    } catch (e) {
      debugPrint('Startup notification error: $e');
    }
  }

  static Future<void> cancelStartupAlarm() async {
    await _notificationsPlugin.cancel(id: startupAlarmId);
  }

  static Future<void> showNotification(String title, String body) async {
    try {
      const androidDetails = AndroidNotificationDetails(
        'remote_shutdown_alerts',
        'Remote Shutdown Alerts',
        channelDescription: 'Alerts from the remote shutdown desktop app.',
        importance: Importance.high,
        priority: Priority.high,
      );

      const notificationDetails = NotificationDetails(android: androidDetails);

      await _notificationsPlugin.show(
        id: DateTime.now().millisecondsSinceEpoch.remainder(100000),
        title: title,
        body: body,
        notificationDetails: notificationDetails,
      );
    } catch (e) {
      debugPrint('Notification error: $e');
    }
  }
}
