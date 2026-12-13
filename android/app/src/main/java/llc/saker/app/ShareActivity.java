package llc.saker.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/**
 * "Share → Saker" from any app: a link, an article or some text becomes a new task with it in the message box,
 * so the person adds what they want ("summarise this", "reply to this") and sends.
 */
public class ShareActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent in = getIntent();
        String subject = in != null ? in.getStringExtra(Intent.EXTRA_SUBJECT) : null;
        CharSequence text = in != null ? in.getCharSequenceExtra(Intent.EXTRA_TEXT) : null;
        StringBuilder task = new StringBuilder();
        if (subject != null && !subject.trim().isEmpty() && (text == null || !text.toString().contains(subject))) {
            task.append(subject.trim()).append('\n');
        }
        if (text != null) task.append(text.toString().trim());
        String body = task.toString().trim();
        startActivity(Launch.newTask(this, body.isEmpty() ? "" : body + "\n\n"));
        finish();
    }
}
