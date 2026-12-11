package dev.qianmo.canview;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

/**
 * Serves only the staged update APK, read-only, to the system package installer.
 * Not exported: access needs the one-shot read grant on the install intent.
 */
public final class UpdateApkProvider extends ContentProvider {
    static final String NAME="update.apk",MIME="application/vnd.android.package-archive";

    static File folder(Context context){return new File(context.getCacheDir(),"updates");}
    static File file(Context context){return new File(folder(context),NAME);}
    static Uri uri(Context context){return Uri.parse("content://"+context.getPackageName()+".updates/"+NAME);}

    private File resolve(Uri uri)throws FileNotFoundException{
        if(!("/"+NAME).equals(uri.getPath()))throw new FileNotFoundException("unknown file");
        File file=file(getContext());
        if(!file.isFile())throw new FileNotFoundException("no staged update");
        return file;
    }
    @Override public boolean onCreate(){return true;}
    @Override public String getType(Uri uri){return ("/"+NAME).equals(uri.getPath())?MIME:null;}
    @Override public ParcelFileDescriptor openFile(Uri uri,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new SecurityException("read-only");
        return ParcelFileDescriptor.open(resolve(uri),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri uri,String[] projection,String selection,String[] args,String sort){
        File file;
        try{file=resolve(uri);}catch(FileNotFoundException e){return null;}
        MatrixCursor cursor=new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE});
        cursor.addRow(new Object[]{"CAN-Scope-v2-update.apk",file.length()});
        return cursor;
    }
    @Override public Uri insert(Uri uri,ContentValues values){throw new UnsupportedOperationException();}
    @Override public int delete(Uri uri,String selection,String[] args){throw new UnsupportedOperationException();}
    @Override public int update(Uri uri,ContentValues values,String selection,String[] args){throw new UnsupportedOperationException();}
}
