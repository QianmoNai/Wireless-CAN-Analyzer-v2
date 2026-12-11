package dev.qianmo.canview;

/**
 * Every startActivityForResult / requestPermissions code in the App.
 * MainActivity hands each result to AppUpdater first, so two features must
 * never share a code: the shared code would let one consume the other's result.
 */
final class RequestCodes {
 private RequestCodes(){}
 static final int BLE_PERMISSION=10,BLE_ENABLE=11;
 static final int RECONNECT_PERMISSION=12,RECONNECT_ENABLE=13,HOST_WIFI_PERMISSION=14;
 static final int EXPORT_CONFIG=20,IMPORT_CONFIG=21;
 static final int PICK_APK=22,UNKNOWN_SOURCES=23;
 static final int FIRMWARE_PICK=24;
}
