package dev.qianmo.canview;
public final class MonitorCommandsTest {
    public static void main(String[] args) {
        for(int type=0;type<256;type++){
            byte[] p=new byte[20];p[0]=1;p[1]=(byte)type;p[2]=3;p[4]=65;
            if(type!=0x13&&MonitorCommands.allowed(p))throw new AssertionError("Unexpected command "+type);
        }
        for(int rate:new int[]{125000,250000,500000,1000000}){
            byte[] p=new byte[20];p[0]=1;p[1]=0x12;for(int i=0;i<4;i++)p[4+i]=(byte)(rate>>>(8*i));
            if(!MonitorCommands.allowed(p))throw new AssertionError("Rate denied");
            p[3]=8;if(MonitorCommands.allowed(p))throw new AssertionError("Invalid flags accepted");
        }
        if(MonitorCommands.allowed(null)||MonitorCommands.allowed(new byte[19]))throw new AssertionError();
        byte[] p=new byte[20];p[0]=1;p[1]=0x13;p[2]=16;if(!MonitorCommands.allowed(p))throw new AssertionError();
        byte[] manual=new byte[20];manual[0]=1;manual[1]=0x10;
        if(!"CAN_COMMAND_INVALID".equals(MonitorCommands.manualRejection(manual)))throw new AssertionError("CAN rejection code");
        if(!"CAN_COMMAND_INVALID".equals(MonitorCommands.manualRejection(new byte[19])))throw new AssertionError("format rejection code");
        p[2]=17;if(MonitorCommands.allowed(p))throw new AssertionError();
        p[2]=0;if(MonitorCommands.allowed(p))throw new AssertionError();
        byte[] uart=new byte[20];uart[0]=1;uart[1]=0x18;uart[2]=12;uart[16]=1;
        for(int i=4;i<16;i++)uart[i]=(byte)(i*19);
        if(!MonitorCommands.allowed(uart))throw new AssertionError("Binary UART denied");
        uart[2]=13;if(MonitorCommands.allowed(uart))throw new AssertionError("UART length");
        uart[2]=1;if(MonitorCommands.allowed(uart))throw new AssertionError("UART padding");
        java.util.Arrays.fill(uart,5,16,(byte)0);uart[16]=0;
        if(MonitorCommands.allowed(uart))throw new AssertionError("UART token");
        uart[16]=1;uart[3]=1;if(MonitorCommands.allowed(uart))throw new AssertionError("UART flags");
        uart[3]=0;if(!MonitorCommands.allowed(uart))throw new AssertionError("UART byte denied");
        byte[] remote=new byte[20];remote[0]=1;remote[1]=0x19;remote[16]=1;
        if(!MonitorCommands.allowed(remote))throw new AssertionError("Remote query denied");
        for(int i=2;i<16;i++){byte[] bad=remote.clone();bad[i]=(byte)255;if(MonitorCommands.allowed(bad))throw new AssertionError("Query reserved "+i);}
        remote[2]=1;remote[3]=6;remote[5]=1;
        java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(remote).order(java.nio.ByteOrder.LITTLE_ENDIAN);
        for(int rate:new int[]{9600,19200,38400,57600,115200,230400,460800,921600}){
            b.putInt(8,rate);if(!MonitorCommands.allowed(remote))throw new AssertionError("Remote baud denied");
        }
        b.putInt(8,12345);if(MonitorCommands.allowed(remote))throw new AssertionError("Invalid remote baud");
        b.putInt(8,115200);
        for(int i:new int[]{2,3,4,5,6,7,12,13,14,15}){byte[] bad=remote.clone();bad[i]=(byte)255;if(MonitorCommands.allowed(bad))throw new AssertionError("Remote bounds "+i);}
        for(int mask=1;mask<=7;mask++){
            remote[3]=(byte)mask;remote[4]=(byte)((mask&1)!=0?4:0);remote[5]=(byte)((mask&2)!=0?1:0);b.putInt(8,(mask&4)!=0?115200:0);
            // Only CAN/UART and UART baud are remote settings; network mode stays local.
            if(MonitorCommands.allowed(remote)!=((mask&1)==0))throw new AssertionError("Mask "+mask);
        }
        remote[3]=6;remote[4]=0;remote[5]=1;b.putInt(8,115200);
        b.putInt(16,0);if(MonitorCommands.allowed(remote))throw new AssertionError("Zero remote token");
        byte[] pair=new byte[20];pair[0]=1;pair[1]=0x1f;pair[2]=1;pair[16]=1;
        if(!MonitorCommands.allowed(pair))throw new AssertionError("Pair window denied");
        pair[2]=9;if(MonitorCommands.allowed(pair))throw new AssertionError("Invalid pair op accepted");
        System.out.println("PASS: production native command filter rejects arbitrary CAN, pulse, stop, demo and unknown commands; settings remain available (exact query covered separately).");
    }
}
