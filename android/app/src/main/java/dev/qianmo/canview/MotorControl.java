package dev.qianmo.canview;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Map;

/**
 * Developer-mode motor frames and the device-side motor guard (watchdog) packets.
 * Same layouts and limits as desktop/can_scope/motor_control.py; see the
 * "Developer-mode motor guard" section of docs/PROTOCOL.md. Plain Java, no Android types.
 */
final class MotorControl {
    private MotorControl() {}

    static final int GUARD_COMMAND = 0x24, GUARD_EVENT = 0x25;
    static final int GUARD_ARM = 1, GUARD_RENEW = 2, GUARD_STOP = 3;
    static final int GUARD_TIMEOUT_MS = 300;
    static final int GUARD_OK = 0, GUARD_TRIPPED = 1, GUARD_REJECTED = 2, GUARD_DONE = 3;
    static final int GUARD_REASON_BUSY = 5;
    static final int STREAM_MIN_HZ = 1, STREAM_MAX_HZ = 100;
    static final double DM_KP_MAX = 500, DM_KD_MAX = 5;
    // Force-position frame (motor-sdk control_pos_force): float position, then u16
    // speed limit ×100 and u16 current limit (per unit of the drive's maximum) ×10000,
    // both 0–10000; so the speed limit is at most 100 rad/s.
    static final double DM_FORCEPOS_V_MAX = 100;
    static final int DM_FORCEPOS_SCALE_V = 100, DM_FORCEPOS_SCALE_I = 10000;
    // Host control loops send setpoints with a TTL; see MotorSession.setpoint.
    static final int SETPOINT_TTL_MIN_MS = 50, SETPOINT_TTL_MAX_MS = 2000;
    static final int DM_CTRL_MODE_RID = 0x0A, DM_PARAMETER_ID = 0x7FF;

    /**
     * Read request for the Damiao CTRL_MODE register: STD 0x7FF, [ID_L, ID_H, 33, 0A].
     * Read only; the reply comes back on the motor's Master ID and the page correlates it.
     */
    static byte[] dmReadMode(String profile, int channel, int id) {
        if (profile == null || !profile.startsWith("dm") || profile.equals("dm_imu_l1"))
            throw new IllegalArgumentException("只有达妙电机可以读取控制模式");
        if (channel != 1 && channel != 2) throw new IllegalArgumentException("CAN 通道无效");
        if (id < 1 || id > 0x7FE) throw new IllegalArgumentException("达妙电机 ID 超出范围");
        return canCommand(DM_PARAMETER_ID, new byte[]{(byte) id, (byte) (id >> 8), 0x33, (byte) DM_CTRL_MODE_RID}, channel, 0);
    }

    static String guardReason(int reason) {
        switch (reason) {
            case 1: return "设备端看门狗：上位机心跳超时";
            case 2: return "设备端看门狗：与上位机的连接已断开";
            case 3: return "已按停止命令停止";
            case 4: return "设备已切换到 UART 数据";
            case 5: return "上一台电机的停止帧尚未发送完成";
            default: return "";
        }
    }

    /**
     * Heartbeat summary of a trip event (status 1): u16@12 ms from the arm to the
     * first renewal (0xFFFF none), u16@14 renewals. Older firmware leaves both
     * zero, which no lease produces, and gets no summary.
     */
    static String guardHeartbeats(byte[] p) {
        int first = (p[12] & 255) | (p[13] & 255) << 8, renews = (p[14] & 255) | (p[15] & 255) << 8;
        if (first == 0xFFFF) return "（设备记录：接管后未处理到任何心跳）";
        if (first == 0 && renews == 0) return "";
        return "（设备记录：接管后 " + first + (first == 0xFFFE ? "+" : "") + " ms 处理首条心跳，共处理 " + renews + " 条）";
    }

    static byte[] packet(int kind, int a, int b, int x, int token) {
        ByteBuffer p = ByteBuffer.allocate(20).order(ByteOrder.LITTLE_ENDIAN);
        p.put((byte) 1).put((byte) kind).put((byte) a).put((byte) b).putInt(x).putInt(0).putInt(0).putInt(token);
        return p.array();
    }

    static byte[] guardArm(int slot, int channel, int identifier, byte[] data, int token) {
        if (slot < 0 || slot >= 4 || (channel != 1 && channel != 2) || identifier < 1 || identifier > 0x7FF || data == null || data.length != 8)
            throw new IllegalArgumentException("看门狗参数无效");
        byte[] p = packet(GUARD_COMMAND, GUARD_ARM, slot | ((channel - 1) << 4), identifier, token);
        System.arraycopy(data, 0, p, 8, 8);
        return p;
    }

    static byte[] guardRenew(int token) { return packet(GUARD_COMMAND, GUARD_RENEW, 0, 0, token); }

    static byte[] guardStop(int token) { return packet(GUARD_COMMAND, GUARD_STOP, 0, 0, token); }

    /** Classic standard data frame (command 0x10), DLC = data length. */
    static byte[] canCommand(int identifier, byte[] data, int channel, int token) {
        if (identifier < 0 || identifier > 0x7FF || (channel != 1 && channel != 2) || data == null || data.length > 8)
            throw new IllegalArgumentException("CAN 帧参数无效");
        byte[] p = packet(0x10, (channel - 1) << 5, data.length, identifier, token);
        System.arraycopy(data, 0, p, 8, data.length);
        return p;
    }

    static int token(byte[] p) { return MonitorCommands.read32(p, 16); }

    /** FF×7 followed by FB/FC/FD/FE: clear error, enable, disable, set zero. */
    static boolean isDmSpecial(byte[] data) {
        if (data == null || data.length != 8) return false;
        for (int i = 0; i < 7; i++) if ((data[i] & 255) != 0xFF) return false;
        int last = data[7] & 255;
        return last >= 0xFB && last <= 0xFE;
    }

    static int dmSpecialCode(String action) {
        if ("enable".equals(action)) return 0xFC;
        if ("disable".equals(action)) return 0xFD;
        if ("setZero".equals(action)) return 0xFE;
        if ("clearError".equals(action)) return 0xFB;
        return -1;
    }

    static int dmModeOffset(String mode) {
        if ("mit".equals(mode)) return 0;
        if ("posvel".equals(mode)) return 0x100;
        if ("velocity".equals(mode)) return 0x200;
        if ("forcepos".equals(mode)) return 0x300;
        return -1;
    }

    static double number(Map<String, Double> values, String key, double low, double high, String label) {
        Double value = values == null ? null : values.get(key);
        if (value == null || value.isNaN() || value.isInfinite()) throw new IllegalArgumentException(label + "无效");
        if (value < low || value > high) throw new IllegalArgumentException(label + "超出范围 " + plain(low) + " ～ " + plain(high));
        return value;
    }

    private static String plain(double value) {
        return value == Math.rint(value) && Math.abs(value) < 1e15 ? String.valueOf((long) value) : String.valueOf(value);
    }

    /** Truncates like the official float_to_uint (Damiao SocketCAN / STM32 routines). */
    static int toUint(double value, double low, double high, int bits) {
        return (int) ((value - low) * ((1 << bits) - 1) / (high - low));
    }

    /** A CAN frame: standard identifier and payload. */
    static final class Frame {
        final int id;
        final byte[] data;
        Frame(int id, byte[] data) { this.id = id; this.data = data; }
    }

    /** One motor from the roster, validated again on the native side. */
    static final class Target {
        final String profile, family, mode;
        final int channel, id, group, slot, limit;
        final double pMax, vMax, tMax;

        /** limits are NaN for DJI profiles; mode is ignored for DJI. */
        Target(String profile, int channel, int id, String mode, double pMax, double vMax, double tMax) {
            if (channel != 1 && channel != 2) throw new IllegalArgumentException("CAN 通道无效");
            this.profile = profile;
            this.channel = channel;
            this.id = id;
            int[] groups;
            int max;
            if ("c620".equals(profile)) { groups = new int[]{0x200, 0x1FF}; limit = 16384; max = 8; }
            else if ("c610".equals(profile)) { groups = new int[]{0x200, 0x1FF}; limit = 10000; max = 8; }
            // Voltage mode only; manual v1.4 (2023.10) narrows v1.2's ±30000 to ±25000.
            else if ("gm6020".equals(profile)) { groups = new int[]{0x1FF, 0x2FF}; limit = 25000; max = 7; }
            else { groups = null; limit = 0; max = 0; }
            if (groups != null) {
                if (id < 1 || id > max) throw new IllegalArgumentException("大疆电机 ID 超出范围");
                family = "dji";
                this.mode = null;
                group = groups[(id - 1) / 4];
                slot = (id - 1) % 4;
                this.pMax = this.vMax = this.tMax = Double.NaN;
                return;
            }
            if (profile == null || !profile.startsWith("dm") || profile.equals("dm_imu_l1"))
                throw new IllegalArgumentException("该型号不支持开发者控制");
            family = "dm";
            group = slot = 0;
            int offset = dmModeOffset(mode);
            if (offset < 0) throw new IllegalArgumentException("该达妙模式暂不支持开发者控制（支持 MIT、位置速度、速度、力位混合）");
            this.mode = mode;
            if (id < 1 || id > 0x7FE || id + offset > 0x7FE) throw new IllegalArgumentException("达妙电机 ID 超出范围");
            this.pMax = limitValue(pMax, "P_MAX");
            this.vMax = limitValue(vMax, "V_MAX");
            this.tMax = limitValue(tMax, "T_MAX");
        }

        private static double limitValue(double value, String label) {
            if (Double.isNaN(value) || Double.isInfinite(value)) throw new IllegalArgumentException(label + "无效");
            if (value < 1e-6 || value > 1e6) throw new IllegalArgumentException(label + "超出范围 0.000001 ～ 1000000");
            return value;
        }

        boolean dji() { return "dji".equals(family); }

        int commandId() { return dji() ? group : id + dmModeOffset(mode); }

        Frame special(String action) {
            int code = dmSpecialCode(action);
            if (dji() || code < 0) throw new IllegalArgumentException("该电机不支持此操作");
            byte[] data = new byte[8];
            for (int i = 0; i < 7; i++) data[i] = (byte) 0xFF;
            data[7] = (byte) code;
            return new Frame(commandId(), data);
        }

        /** DM: disable at the control ID. DJI: zero the whole 4-motor group. */
        Frame stopFrame() { return dji() ? new Frame(group, new byte[8]) : special("disable"); }

        /** null for DJI, which has no enable command. */
        Frame enableFrame() { return dji() ? null : special("enable"); }

        Frame setpoint(Map<String, Double> values) {
            if (dji()) {
                double value = number(values, "raw", -limit, limit, "给定值");
                short raw = (short) Math.round(value);
                byte[] data = new byte[8];
                data[slot * 2] = (byte) (raw >> 8);
                data[slot * 2 + 1] = (byte) raw;
                return new Frame(group, data);
            }
            if ("velocity".equals(mode)) {
                float v = (float) number(values, "v", -vMax, vMax, "速度");
                return new Frame(commandId(), ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN).putFloat(v).array());
            }
            if ("posvel".equals(mode)) {
                float position = (float) number(values, "p", -pMax, pMax, "位置");
                float speed = (float) number(values, "v", 0, vMax, "速度上限");
                return new Frame(commandId(), ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN).putFloat(position).putFloat(speed).array());
            }
            if ("forcepos".equals(mode)) {
                float position = (float) number(values, "p", -pMax, pMax, "位置");
                double speed = number(values, "v", 0, Math.min(vMax, DM_FORCEPOS_V_MAX), "速度上限");
                double current = number(values, "i", 0, 1, "电流上限（标幺值）");
                return new Frame(commandId(), ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN).putFloat(position)
                    .putShort((short) Math.round(speed * DM_FORCEPOS_SCALE_V)).putShort((short) Math.round(current * DM_FORCEPOS_SCALE_I)).array());
            }
            int p = toUint(number(values, "p", -pMax, pMax, "位置"), -pMax, pMax, 16);
            int v = toUint(number(values, "v", -vMax, vMax, "速度"), -vMax, vMax, 12);
            int kp = toUint(number(values, "kp", 0, DM_KP_MAX, "Kp"), 0, DM_KP_MAX, 12);
            int kd = toUint(number(values, "kd", 0, DM_KD_MAX, "Kd"), 0, DM_KD_MAX, 12);
            int t = toUint(number(values, "t", -tMax, tMax, "扭矩"), -tMax, tMax, 12);
            byte[] data = {(byte) (p >> 8), (byte) p, (byte) (v >> 4), (byte) (((v & 0xF) << 4) | (kp >> 8)), (byte) kp,
                (byte) (kd >> 4), (byte) (((kd & 0xF) << 4) | (t >> 8)), (byte) t};
            // Extreme setpoints can pack into a special command (e.g. set zero);
            // those only go out through their explicit buttons.
            if (isDmSpecial(data))
                throw new IllegalArgumentException("该给定的编码与达妙特殊指令（使能 / 失能 / 清错 / 设零）相同，已拒绝；请把任一数值稍微调小");
            return new Frame(commandId(), data);
        }
    }
}
