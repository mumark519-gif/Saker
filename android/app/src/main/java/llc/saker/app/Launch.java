package llc.saker.app;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;

import com.google.androidbrowserhelper.trusted.LauncherActivity;

/** Opens Saker (the Trusted Web Activity) at a page of Saker Work, e.g. a new task with text already filled in. */
final class Launch {
    /** ?app=android tells the site it's in the Play Store app (no plans or checkout); the part after # is the page. */
    static final String WORK = "https://work.saker.llc/?app=android#/";
    static final String CODE = "https://code.saker.llc/app?app=android";

    private Launch() {}

    static Intent work(Context context, String page) {
        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(WORK + page), context, LauncherActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return intent;
    }

    /** A new task with this text in the message box (the person reads it and presses send). */
    static Intent newTask(Context context, String text) {
        String clean = text == null ? "" : text.trim();
        if (clean.length() > 4000) clean = clean.substring(0, 4000);
        return work(context, clean.isEmpty() ? "" : "?q=" + Uri.encode(clean));
    }

    static Intent code(Context context) {
        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(CODE), context, LauncherActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return intent;
    }
}
