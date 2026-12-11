package llc.saker.app;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.provider.AlarmClock;
import android.provider.CalendarContract;
import android.widget.Toast;

import java.util.ArrayList;

/**
 * Saker's phone actions: the web app shows a card (set an alarm, start a timer, add a calendar event, call, open a
 * map) and the person taps it. That opens a saker-phone:// link, and this screen hands it to the phone's own Clock,
 * Calendar, Phone or Maps app, which shows it before anything is saved. It needs no permissions beyond SET_ALARM,
 * and it never reads anything from the phone.
 */
public class PhoneActionActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Uri link = getIntent() != null ? getIntent().getData() : null;
        try {
            Intent target = link == null ? null : intentFor(link);
            if (target == null) {
                Toast.makeText(this, "Saker couldn't open that on this phone.", Toast.LENGTH_LONG).show();
            } else {
                startActivity(target);
            }
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(this, "This phone has no app that can do that.", Toast.LENGTH_LONG).show();
        } catch (IllegalArgumentException e) {
            Toast.makeText(this, "Saker sent something this phone couldn't use.", Toast.LENGTH_LONG).show();
        }
        finish();
    }

    static int number(Uri link, String name, int fallback, int min, int max) {
        String raw = link.getQueryParameter(name);
        if (raw == null) return fallback;
        long value = Long.parseLong(raw.trim());
        if (value < min || value > max) throw new IllegalArgumentException(name);
        return (int) value;
    }

    static String text(Uri link, String name, int max) {
        String raw = link.getQueryParameter(name);
        if (raw == null) return "";
        return raw.length() > max ? raw.substring(0, max) : raw;
    }

    static Intent intentFor(Uri link) {
        if (!"saker-phone".equals(link.getScheme())) return null;
        String action = link.getHost() == null ? "" : link.getHost();
        switch (action) {
            case "alarm": {
                Intent intent = new Intent(AlarmClock.ACTION_SET_ALARM)
                        .putExtra(AlarmClock.EXTRA_HOUR, number(link, "hour", 7, 0, 23))
                        .putExtra(AlarmClock.EXTRA_MINUTES, number(link, "minute", 0, 0, 59))
                        .putExtra(AlarmClock.EXTRA_MESSAGE, text(link, "label", 120))
                        .putExtra(AlarmClock.EXTRA_SKIP_UI, false);
                String days = link.getQueryParameter("days");
                if (days != null && !days.isEmpty()) {
                    ArrayList<Integer> list = new ArrayList<>();
                    for (String day : days.split(",")) {
                        int d = Integer.parseInt(day.trim());
                        if (d < 1 || d > 7) throw new IllegalArgumentException("days");
                        list.add(d);
                    }
                    intent.putExtra(AlarmClock.EXTRA_DAYS, list);
                }
                return intent;
            }
            case "timer":
                return new Intent(AlarmClock.ACTION_SET_TIMER)
                        .putExtra(AlarmClock.EXTRA_LENGTH, number(link, "seconds", 60, 1, 86400))
                        .putExtra(AlarmClock.EXTRA_MESSAGE, text(link, "label", 120))
                        .putExtra(AlarmClock.EXTRA_SKIP_UI, false);
            case "event": {
                long start = Long.parseLong(text(link, "start", 20));
                long end = Long.parseLong(text(link, "end", 20));
                if (end <= start) throw new IllegalArgumentException("end");
                return new Intent(Intent.ACTION_INSERT)
                        .setData(CalendarContract.Events.CONTENT_URI)
                        .putExtra(CalendarContract.Events.TITLE, text(link, "title", 200))
                        .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, start)
                        .putExtra(CalendarContract.EXTRA_EVENT_END_TIME, end)
                        .putExtra(CalendarContract.Events.EVENT_LOCATION, text(link, "location", 200))
                        .putExtra(CalendarContract.Events.DESCRIPTION, text(link, "notes", 1000));
            }
            case "call": {
                String number = text(link, "number", 20).replaceAll("[^0-9+]", "");
                if (number.length() < 5) throw new IllegalArgumentException("number");
                // Opens the dialer with the number: the person presses call.
                return new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(number)));
            }
            case "map":
                return new Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=" + Uri.encode(text(link, "q", 200))));
            default:
                return null;
        }
    }
}
