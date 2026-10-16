"""F-66 : décision du comité national (référence et date, facultatives) sur un tarif. Additif."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('coptapp', '0067_lot3_unicite')]

    operations = [
        migrations.AddField('tariffrais', 'decision_reference', models.CharField(blank=True, default='', max_length=100, verbose_name='décision du comité national (référence)')),
        migrations.AddField('tariffrais', 'decision_date', models.DateField(blank=True, null=True, verbose_name='décision du comité national (date)')),
    ]
