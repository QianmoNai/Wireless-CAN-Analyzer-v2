package dev.qianmo.canview;
/** Transport allowlist for monitoring, feedback queries and manual raw CAN/FD sends. */
final class MonitorCommands {
    static String manualRejection(byte[] data) {
        if(data==null||data.length!=20||data[0]!=1)return "CAN_COMMAND_INVALID";
        int command=data[1]&255;
        if(command==0x10)return manualClassicValid(data)?null:"CAN_COMMAND_INVALID";
        if(command==0x1e)return manualFdFragmentValid(data)?null:"CAN_COMMAND_INVALID";
        return null;
    }

    static boolean manualClassicValid(byte[] data) {
        if(data==null||data.length!=20||data[0]!=1||(data[1]&255)!=0x10)return false;
        int flags=data[2]&255,dlc=data[3]&255,id=read32(data,4),token=read32(data,16);
        if((flags&~0x63)!=0||dlc>8||token==0)return false;
        int channel=((flags>>5)&3)+1;
        if(id<0||channel>2||((flags&1)==0?id>0x7ff:id>0x1fffffff))return false;
        if((flags&2)!=0){for(int i=8;i<16;i++)if(data[i]!=0)return false;return true;}
        for(int i=8+dlc;i<16;i++)if(data[i]!=0)return false;
        return true;
    }

    static boolean manualFdFragmentValid(byte[] data) {
        if(data==null||data.length!=20||data[0]!=1||(data[1]&255)!=0x1e)return false;
        int flags=data[2]&255,dlc=data[3]&255,id=read32(data,4),index=data[8]&255,count=data[9]&255;
        int length=data[10]&255,channel=data[11]&255,token=read32(data,16);
        final int[] lengths={0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
        if((flags&4)==0||(flags&0x80)!=0||index>=count||count<1||count>16||token==0)return false;
        if(dlc>=lengths.length||length!=lengths[dlc]||channel<1||channel>2)return false;
        if(id<0||(((flags>>5)&3)+1)!=channel||((flags&1)==0?id>0x7ff:id>0x1fffffff))return false;
        if((flags&2)!=0&&(length!=0||count!=1||dlc!=0))return false;
        int expected=Math.max(1,(length+3)/4);if(count!=expected)return false;
        int used=Math.max(0,Math.min(4,length-index*4));
        for(int i=12+used;i<16;i++)if(data[i]!=0)return false;
        return true;
    }
    static int channel(byte[] p) { return p[1]==0x1e ? p[11]&255 : 1+((p[2]>>>5)&1); }
    static int read32(byte[] data,int offset){return (data[offset]&255)|((data[offset+1]&255)<<8)|((data[offset+2]&255)<<16)|((data[offset+3]&255)<<24);}

    static boolean allowed(byte[] data) {
        if(data==null||data.length!=20||data[0]!=1)return false;
        int command=data[1]&255;
        if(command==0x19){
            // Existing remote settings only: match firmware's complete validation.
            java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN);
            if(data[6]!=0||data[7]!=0||b.getInt(12)!=0||b.getInt(16)==0)return false;
            int action=data[2]&255,mask=data[3]&255,network=data[4]&255,kind=data[5]&255,baud=b.getInt(8);
            if(action==0)return mask==0&&network==0&&kind==0&&baud==0;
            // Hosts only change CAN/UART (2) and UART baud (4); never the network mode (1).
            if(action!=1||mask==0||(mask&~6)!=0||network!=0||((mask&2)!=0?kind>1:kind!=0))return false;
            if((mask&4)==0)return baud==0;
            for(int rate:new int[]{9600,19200,38400,57600,115200,230400,460800,921600})if(baud==rate)return true;
            return false;
        }
        if(command==0x1f){
            int op=data[2]&255;
            if(op<1||op>4||data[3]!=0)return false;
            for(int i=4;i<16;i++)if(data[i]!=0)return false;
            return data[16]!=0||data[17]!=0||data[18]!=0||data[19]!=0;
        }
        if(command==0x18){
            int n=data[2]&255;if(n<1||n>12||data[3]!=0)return false;
            for(int i=4+n;i<16;i++)if(data[i]!=0)return false;
            return data[16]!=0||data[17]!=0||data[18]!=0||data[19]!=0;
        }
        if(command==0x16||command==0x17){
            java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN);
            if(b.getInt(12)!=0||b.getInt(16)==0)return false;
            int id=b.getInt(4),feedback=b.getInt(8),a=data[2]&255,f=data[3]&255;
            return command==0x16?a<32&&f<=2&&id>=1&&id<=(f==0?8:0x7fe)&&feedback>=0&&feedback<=0x7ff:a<=3&&f<=32&&(a==2?id>=0&&id<f:id==0)&&(a==2?feedback>=0&&feedback<=1000:feedback==0);
        }
        if(command==0x14||command==0x15){
            if(data[2]!=0||data[3]!=0)return false;
            for(int i=12;i<16;i++)if(data[i]!=0)return false;
            java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(data).order(java.nio.ByteOrder.LITTLE_ENDIAN);
            int id=b.getInt(4),hz=b.getInt(8);
            return command==0x15?id==0&&hz==0:id>=1&&id<=0x7fe&&hz>=0&&hz<=1000;
        }
        if(command==0x10){
            // Official DM refresh_motor_status: STD 0x7FF, DLC 4, [ID_L, ID_H, CC, 00].
            if(data[2]!=0||data[3]!=4||(data[4]&255)!=0xff||data[5]!=7||data[6]!=0||data[7]!=0||(data[10]&255)!=0xcc||data[11]!=0)return false;
            int id=(data[8]&255)|((data[9]&255)<<8);if(id<1||id>0x7fe)return false;
            for(int i=12;i<16;i++)if(data[i]!=0)return false;return true;
        }
        if(command==0x13)return data[2]>0&&data[2]<=16&&data[3]==0;
        if(command!=0x12||data[2]!=0||data[3]!=0)return false;
        int rate=(data[4]&255)|((data[5]&255)<<8)|((data[6]&255)<<16)|((data[7]&255)<<24);
        return rate==125000||rate==250000||rate==500000||rate==1000000;
    }
}
