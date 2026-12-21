package br.com.ijadrones.larvascan;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.DatabaseUtils;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Accessed exclusively on the storage worker. One queue belongs to one paired account. */
final class ReportQueue extends SQLiteOpenHelper {
    static final int LIMIT=60;
    static final long TTL=7L*24*60*60*1000;
    private static final String ALIAS="ija.reports.v1";
    private SecretKey key;

    static final class Device {
        final String base,name,token;
        Device(String base,String name,String token) {this.base=base;this.name=name;this.token=token;}
    }
    static final class Entry {
        final long row;
        final byte[] body;
        Entry(long row,byte[] body) {this.row=row;this.body=body;}
    }

    ReportQueue(Context app) {super(app,"ija-reports.db",null,1);}
    ReportQueue(Context app,SecretKey key) {this(app);this.key=key;}

    @Override public void onConfigure(SQLiteDatabase db) {
        // Ensure deleted rows are overwritten, including on older controllers.
        try(Cursor c=db.rawQuery("PRAGMA secure_delete=ON",null)) {c.moveToFirst();}
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE device (id INTEGER PRIMARY KEY CHECK(id=1), base TEXT NOT NULL, name TEXT NOT NULL, token BLOB NOT NULL)");
        db.execSQL("CREATE TABLE pending (id INTEGER PRIMARY KEY AUTOINCREMENT, taken INTEGER NOT NULL, body BLOB NOT NULL)");
    }
    @Override public void onUpgrade(SQLiteDatabase db,int oldVersion,int newVersion) {
        throw new IllegalStateException("Unexpected report database version");
    }

    private SecretKey key() throws GeneralSecurityException {
        if(key!=null) return key;
        try {
            KeyStore keys=KeyStore.getInstance("AndroidKeyStore");
            keys.load(null);
            key=(SecretKey)keys.getKey(ALIAS,null);
            if(key==null) {
                KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
                generator.init(new KeyGenParameterSpec.Builder(ALIAS,
                        KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                        .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
                key=generator.generateKey();
            }
            return key;
        } catch(java.io.IOException e) {throw new GeneralSecurityException(e);}
    }

    // Android 5.x predates symmetric Keystore keys. Its app-private database is
    // excluded from backups. Never downgrade storage on 6+ after a key error.
    private byte[] seal(byte[] value,String purpose) throws GeneralSecurityException {
        if(Build.VERSION.SDK_INT<23 && key==null) return value;
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,key());
        cipher.updateAAD(purpose.getBytes(StandardCharsets.UTF_8));
        byte[] nonce=cipher.getIV();
        if(nonce.length!=12) throw new GeneralSecurityException();
        byte[] encrypted=cipher.doFinal(value);
        byte[] result=Arrays.copyOf(nonce,nonce.length+encrypted.length);
        System.arraycopy(encrypted,0,result,nonce.length,encrypted.length);
        return result;
    }

    private byte[] open(byte[] value,String purpose) throws GeneralSecurityException {
        if(Build.VERSION.SDK_INT<23 && key==null) return value;
        if(value.length<28) throw new GeneralSecurityException();
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,value,0,12));
        cipher.updateAAD(purpose.getBytes(StandardCharsets.UTF_8));
        return cipher.doFinal(value,12,value.length-12);
    }

    Device device() throws GeneralSecurityException {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT base,name,token FROM device",null)) {
            if(!c.moveToFirst()) return null;
            String base=c.getString(0);
            String token=new String(open(c.getBlob(2),base),StandardCharsets.UTF_8);
            return new Device(base,c.getString(1),token);
        }
    }

    void pair(Device d) throws GeneralSecurityException {
        ContentValues values=new ContentValues();
        values.put("id",1);
        values.put("base",d.base);
        values.put("name",d.name);
        values.put("token",seal(d.token.getBytes(StandardCharsets.UTF_8),d.base));
        SQLiteDatabase db=getWritableDatabase();
        db.beginTransaction();
        try {
            db.insertOrThrow("device",null,values);
            db.delete("pending",null,null);
            db.setTransactionSuccessful();
        } finally {db.endTransaction();}
    }

    void clear(boolean disconnect) {
        SQLiteDatabase db=getWritableDatabase();
        db.beginTransaction();
        try {
            db.delete("pending",null,null);
            if(disconnect) db.delete("device",null,null);
            db.setTransactionSuccessful();
        } finally {db.endTransaction();}
    }

    int size() {return (int)DatabaseUtils.queryNumEntries(getReadableDatabase(),"pending");}
    int expire(long now) {
        return getWritableDatabase().delete("pending","taken<=?",new String[]{Long.toString(now-TTL)});
    }
    long firstExpiry() {
        return DatabaseUtils.longForQuery(getReadableDatabase(),"SELECT MIN(taken) FROM pending",null)+TTL;
    }
    boolean add(byte[] bytes,long taken) throws GeneralSecurityException {
        expire(taken);
        if(size()>=LIMIT) return false;
        ContentValues values=new ContentValues();
        values.put("taken",taken);
        values.put("body",seal(bytes,Long.toString(taken)));
        getWritableDatabase().insertOrThrow("pending",null,values);
        return true;
    }
    Entry next() throws GeneralSecurityException {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT id,taken,body FROM pending ORDER BY id LIMIT 1",null)) {
            return c.moveToFirst()?new Entry(c.getLong(0),open(c.getBlob(2),Long.toString(c.getLong(1)))):null;
        }
    }
    void remove(Entry entry) {
        getWritableDatabase().delete("pending","id=?",new String[]{Long.toString(entry.row)});
    }
}
