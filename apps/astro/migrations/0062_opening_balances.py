from datetime import date
from django.db import migrations


def backfill(apps, schema_editor):
    Profile = apps.get_model("astro", "Profile")
    BalanceEntry = apps.get_model("astro", "BalanceEntry")
    WeeklyScore = apps.get_model("astro", "WeeklyScore")
    alias = schema_editor.connection.alias
    for p in Profile.objects.using(alias).iterator():
        BalanceEntry.objects.using(alias).get_or_create(user_id=p.user_id, reference="opening",
            defaults={"reason": "opening", "xp_delta": p.xp, "coins_delta": p.coins,
                "xp_after": p.xp, "coins_after": p.coins})
        if p.week_key:
            try:
                year, week = p.week_key.split("-")
                start = date.fromisocalendar(int(year), int(week), 1)
            except (ValueError, TypeError):
                continue
            WeeklyScore.objects.using(alias).get_or_create(user_id=p.user_id, week_start=start,
                defaults={"xp": p.weekly_xp, "perfect": p.week_perfect, "division": p.division})


class Migration(migrations.Migration):
    dependencies = [("astro", "0061_leagueclosure_checkout_attempt_balanceentry_and_more")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
