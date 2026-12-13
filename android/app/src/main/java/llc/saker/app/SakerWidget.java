package llc.saker.app;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;

/** The home-screen widget: "Ask Saker" (new task), a microphone (speak a task) and a camera (a task with a photo). */
public class SakerWidget extends AppWidgetProvider {

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) {
            RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_saker);
            views.setOnClickPendingIntent(R.id.widget_ask, open(context, 1, Launch.newTask(context, "")));
            views.setOnClickPendingIntent(R.id.widget_voice, open(context, 2, new Intent(context, VoiceActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)));
            views.setOnClickPendingIntent(R.id.widget_photo, open(context, 3, Launch.work(context, "?attach=photo")));
            manager.updateAppWidget(id, views);
        }
    }

    private static PendingIntent open(Context context, int code, Intent intent) {
        return PendingIntent.getActivity(context, code, intent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }
}
