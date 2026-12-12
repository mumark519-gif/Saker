package llc.saker.app;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.os.Bundle;
import android.speech.RecognizerIntent;
import android.widget.Toast;

import java.util.ArrayList;

/**
 * "Speak a task": the phone's own speech recognizer listens, then Saker opens with the words in the message box.
 * Used by the widget's microphone, the launcher shortcut and the Quick Settings tile. No microphone permission is
 * needed: the recognizer is the phone's (usually Google's) and Saker only gets the text.
 */
public class VoiceActivity extends Activity {
    private static final int LISTEN = 1;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent listen = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_PROMPT, getString(R.string.voice_prompt));
        try {
            startActivityForResult(listen, LISTEN);
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, R.string.voice_missing, Toast.LENGTH_LONG).show();
            startActivity(Launch.newTask(this, ""));
            finish();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == LISTEN && resultCode == RESULT_OK && data != null) {
            ArrayList<String> heard = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (heard != null && !heard.isEmpty()) startActivity(Launch.newTask(this, heard.get(0)));
        }
        finish();
    }
}
