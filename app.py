from collections import defaultdict, OrderedDict
from datetime import date, timedelta
from calendar import monthrange

from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, abort
from sqlalchemy import create_engine, desc, text, inspect as sa_inspect
from sqlalchemy.orm import sessionmaker, scoped_session

from config import Config
from models import Base, Zaehler, Ablesung, Tank, TankAblesung


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    engine = create_engine(app.config['SQLALCHEMY_DATABASE_URI'])
    Base.metadata.create_all(engine)

    # DB-Migration: neue Spalten hinzufügen falls nicht vorhanden
    with engine.connect() as conn:
        zaehler_cols = [c['name'] for c in sa_inspect(engine).get_columns('zaehler')]
        if 'hat_tarife' not in zaehler_cols:
            conn.execute(text('ALTER TABLE zaehler ADD COLUMN hat_tarife BOOLEAN NOT NULL DEFAULT 0'))
            conn.commit()
        ablesung_cols = [c['name'] for c in sa_inspect(engine).get_columns('ablesung')]
        if 'tarif' not in ablesung_cols:
            conn.execute(text('ALTER TABLE ablesung ADD COLUMN tarif VARCHAR(5)'))
            conn.commit()

    Session = scoped_session(sessionmaker(bind=engine))

    @app.teardown_appcontext
    def remove_session(exc):
        Session.remove()

    def get_db():
        return Session()

    def seed_default_zaehler(db):
        if db.query(Zaehler).count() == 0:
            defaults = [
                Zaehler(name='Warmwasser', einheit='m³', farbe='#0d6efd', icon='bi-droplet'),
                Zaehler(name='Strom', einheit='kWh', farbe='#ffc107', icon='bi-lightning-charge'),
                Zaehler(name='Betriebsstunden', einheit='h', farbe='#198754', icon='bi-clock'),
            ]
            db.add_all(defaults)
            db.commit()

    with app.app_context():
        db = get_db()
        seed_default_zaehler(db)

    # ════════════════════════════════════════
    # ZÄHLER
    # ════════════════════════════════════════

    @app.route('/')
    def dashboard():
        db = get_db()
        zaehler_liste = db.query(Zaehler).filter_by(aktiv=True).order_by(Zaehler.id).all()
        return render_template('dashboard.html', zaehler_liste=zaehler_liste)

    @app.route('/zaehler/<int:zaehler_id>/eingabe', methods=['GET', 'POST'])
    def eingabe(zaehler_id):
        db = get_db()
        zaehler = db.get(Zaehler, zaehler_id)
        if not zaehler:
            abort(404)

        if request.method == 'POST':
            datum_str = request.form.get('datum', '')
            try:
                datum = date.fromisoformat(datum_str) if datum_str else date.today()
            except ValueError:
                datum = date.today()

            notiz = request.form.get('notiz', '').strip() or None

            if zaehler.hat_tarife:
                try:
                    wert_ht = float(request.form['wert_ht'].replace(',', '.'))
                    wert_nt = float(request.form['wert_nt'].replace(',', '.'))
                except ValueError:
                    flash('Ungültige Werte – bitte Zahlen eingeben.', 'danger')
                    return redirect(url_for('eingabe', zaehler_id=zaehler_id))
                db.add(Ablesung(zaehler_id=zaehler_id, wert=wert_ht, datum=datum, tarif='HT', notiz=notiz))
                db.add(Ablesung(zaehler_id=zaehler_id, wert=wert_nt, datum=datum, tarif='NT', notiz=notiz))
                db.commit()
                gesamt = round(wert_ht + wert_nt, 3)
                flash(f'HT {wert_ht} + NT {wert_nt} = {gesamt} {zaehler.einheit} eingetragen.', 'success')
            else:
                try:
                    wert = float(request.form['wert'].replace(',', '.'))
                except ValueError:
                    flash('Ungültiger Wert.', 'danger')
                    return redirect(url_for('eingabe', zaehler_id=zaehler_id))
                db.add(Ablesung(zaehler_id=zaehler_id, wert=wert, datum=datum, notiz=notiz))
                db.commit()
                flash(f'Zählerstand {wert} {zaehler.einheit} eingetragen.', 'success')

            return redirect(url_for('dashboard'))

        letzter = zaehler.letzter_stand()
        return render_template('eingabe.html', zaehler=zaehler, letzter=letzter,
                               heute=date.today().isoformat())

    @app.route('/zaehler/<int:zaehler_id>/verlauf')
    def verlauf(zaehler_id):
        db = get_db()
        zaehler = db.get(Zaehler, zaehler_id)
        if not zaehler:
            abort(404)

        ablesungen = db.query(Ablesung).filter_by(zaehler_id=zaehler_id)\
            .order_by(Ablesung.datum, Ablesung.id).all()

        if zaehler.hat_tarife:
            tage = OrderedDict()
            for a in ablesungen:
                if a.datum not in tage:
                    tage[a.datum] = {'HT': None, 'NT': None, 'ht_id': None, 'nt_id': None, 'notiz': None}
                if a.tarif == 'HT':
                    tage[a.datum]['HT'] = a.wert
                    tage[a.datum]['ht_id'] = a.id
                elif a.tarif == 'NT':
                    tage[a.datum]['NT'] = a.wert
                    tage[a.datum]['nt_id'] = a.id
                if a.notiz:
                    tage[a.datum]['notiz'] = a.notiz

            dates = list(tage.keys())
            eintraege = []
            for i, d in enumerate(dates):
                t = tage[d]
                ht, nt = t['HT'], t['NT']
                total = round(ht + nt, 3) if ht is not None and nt is not None else None
                verbrauch_ht = verbrauch_nt = verbrauch = None
                if i > 0:
                    prev = tage[dates[i - 1]]
                    p_ht, p_nt = prev['HT'], prev['NT']
                    if ht is not None and p_ht is not None:
                        verbrauch_ht = round(ht - p_ht, 3)
                    if nt is not None and p_nt is not None:
                        verbrauch_nt = round(nt - p_nt, 3)
                    if verbrauch_ht is not None and verbrauch_nt is not None:
                        verbrauch = round(verbrauch_ht + verbrauch_nt, 3)
                eintraege.append({
                    'datum': d, 'ht': ht, 'nt': nt, 'total': total,
                    'verbrauch_ht': verbrauch_ht, 'verbrauch_nt': verbrauch_nt,
                    'verbrauch': verbrauch, 'notiz': t['notiz'],
                    'ht_id': t['ht_id'], 'nt_id': t['nt_id'],
                })
            eintraege.reverse()
            return render_template('verlauf.html', zaehler=zaehler,
                                   eintraege=eintraege, tarif_modus=True)
        else:
            eintraege = []
            for i, a in enumerate(ablesungen):
                verbrauch = None
                if i > 0:
                    verbrauch = round(a.wert - ablesungen[i - 1].wert, 3)
                eintraege.append({'ablesung': a, 'verbrauch': verbrauch})
            eintraege.reverse()
            return render_template('verlauf.html', zaehler=zaehler,
                                   eintraege=eintraege, tarif_modus=False)

    @app.route('/zaehler/<int:zaehler_id>/diagramme')
    def diagramme(zaehler_id):
        db = get_db()
        zaehler = db.get(Zaehler, zaehler_id)
        if not zaehler:
            abort(404)
        return render_template('diagramme.html', zaehler=zaehler)

    @app.route('/api/zaehler/<int:zaehler_id>/chart-data')
    def chart_data(zaehler_id):
        db = get_db()
        zaehler = db.get(Zaehler, zaehler_id)
        if not zaehler:
            abort(404)

        periode = request.args.get('periode', 'monatlich')
        heute = date.today()

        ablesungen_roh = db.query(Ablesung).filter_by(zaehler_id=zaehler_id)\
            .order_by(Ablesung.datum, Ablesung.id).all()

        if zaehler.hat_tarife:
            tages_summen = defaultdict(float)
            for a in ablesungen_roh:
                tages_summen[a.datum] += a.wert

            class _Punkt:
                def __init__(self, datum, wert):
                    self.datum = datum
                    self.wert = wert

            ablesungen = sorted([_Punkt(d, w) for d, w in tages_summen.items()],
                                 key=lambda x: x.datum)
        else:
            ablesungen = ablesungen_roh

        if periode == 'taeglich':
            labels, werte = _verbrauch_taeglich(ablesungen, heute, tage=30)
        elif periode == 'woechentlich':
            labels, werte = _verbrauch_woechentlich(ablesungen, heute, wochen=12)
        else:
            labels, werte = _verbrauch_monatlich(ablesungen, heute, monate=24)

        return jsonify({
            'labels': labels,
            'werte': werte,
            'einheit': zaehler.einheit,
            'farbe': zaehler.farbe,
        })

    def _interpoliere_wert(ablesungen, ziel_datum):
        if not ablesungen:
            return None
        vor = [a for a in ablesungen if a.datum <= ziel_datum]
        nach = [a for a in ablesungen if a.datum >= ziel_datum]
        if vor:
            return vor[-1].wert
        if nach:
            return nach[0].wert
        return None

    def _verbrauch_taeglich(ablesungen, heute, tage=30):
        tage_liste = [heute - timedelta(days=i) for i in range(tage - 1, -1, -1)]
        labels = [t.strftime('%d.%m.') for t in tage_liste]
        werte = []
        for i, tag in enumerate(tage_liste):
            if i == 0:
                werte.append(0)
                continue
            w_heute = _interpoliere_wert(ablesungen, tag)
            w_gestern = _interpoliere_wert(ablesungen, tage_liste[i - 1])
            if w_heute is not None and w_gestern is not None:
                werte.append(max(round(w_heute - w_gestern, 3), 0))
            else:
                werte.append(0)
        return labels, werte

    def _verbrauch_woechentlich(ablesungen, heute, wochen=12):
        labels, werte = [], []
        for w in range(wochen - 1, -1, -1):
            ende = heute - timedelta(weeks=w)
            start = ende - timedelta(weeks=1)
            w_ende = _interpoliere_wert(ablesungen, ende)
            w_start = _interpoliere_wert(ablesungen, start)
            labels.append(f'KW {ende.isocalendar()[1]:02d}')
            if w_ende is not None and w_start is not None:
                werte.append(max(round(w_ende - w_start, 3), 0))
            else:
                werte.append(0)
        return labels, werte

    def _verbrauch_monatlich(ablesungen, heute, monate=24):
        labels, werte = [], []
        for m in range(monate - 1, -1, -1):
            monat = heute.month - m
            jahr = heute.year
            while monat <= 0:
                monat += 12
                jahr -= 1
            tage_im_monat = monthrange(jahr, monat)[1]
            monatsende = date(jahr, monat, tage_im_monat)
            monatsbeginn = date(jahr, monat, 1)
            w_ende = _interpoliere_wert(ablesungen, monatsende)
            w_start = _interpoliere_wert(ablesungen, monatsbeginn)
            labels.append(f'{monat:02d}/{str(jahr)[2:]}')
            if w_ende is not None and w_start is not None:
                werte.append(max(round(w_ende - w_start, 3), 0))
            else:
                werte.append(0)
        return labels, werte

    @app.route('/einstellungen')
    def einstellungen():
        db = get_db()
        zaehler_liste = db.query(Zaehler).order_by(Zaehler.id).all()
        return render_template('einstellungen.html', zaehler_liste=zaehler_liste)

    @app.route('/einstellungen/neu', methods=['GET', 'POST'])
    def zaehler_neu():
        if request.method == 'POST':
            db = get_db()
            z = Zaehler(
                name=request.form['name'].strip(),
                einheit=request.form['einheit'].strip(),
                farbe=request.form['farbe'],
                icon=request.form['icon'].strip(),
                aktiv='aktiv' in request.form,
                hat_tarife='hat_tarife' in request.form,
            )
            db.add(z)
            db.commit()
            flash(f'Zähler "{z.name}" angelegt.', 'success')
            return redirect(url_for('einstellungen'))
        return render_template('zaehler_form.html', zaehler=None, titel='Neuer Zähler')

    @app.route('/einstellungen/<int:zaehler_id>/bearbeiten', methods=['GET', 'POST'])
    def zaehler_bearbeiten(zaehler_id):
        db = get_db()
        z = db.get(Zaehler, zaehler_id)
        if not z:
            abort(404)
        if request.method == 'POST':
            z.name = request.form['name'].strip()
            z.einheit = request.form['einheit'].strip()
            z.farbe = request.form['farbe']
            z.icon = request.form['icon'].strip()
            z.aktiv = 'aktiv' in request.form
            z.hat_tarife = 'hat_tarife' in request.form
            db.commit()
            flash(f'Zähler "{z.name}" gespeichert.', 'success')
            return redirect(url_for('einstellungen'))
        return render_template('zaehler_form.html', zaehler=z, titel='Zähler bearbeiten')

    @app.route('/einstellungen/<int:zaehler_id>/loeschen', methods=['POST'])
    def zaehler_loeschen(zaehler_id):
        db = get_db()
        z = db.get(Zaehler, zaehler_id)
        if z:
            db.delete(z)
            db.commit()
            flash(f'Zähler "{z.name}" gelöscht.', 'warning')
        return redirect(url_for('einstellungen'))

    @app.route('/ablesung/<int:ablesung_id>/loeschen', methods=['POST'])
    def ablesung_loeschen(ablesung_id):
        db = get_db()
        a = db.get(Ablesung, ablesung_id)
        if a:
            zaehler_id = a.zaehler_id
            db.delete(a)
            db.commit()
            flash('Ablesung gelöscht.', 'warning')
            return redirect(url_for('verlauf', zaehler_id=zaehler_id))
        abort(404)

    # ════════════════════════════════════════
    # TANKS
    # ════════════════════════════════════════

    @app.route('/tanks')
    def tanks():
        db = get_db()
        tank_liste = db.query(Tank).filter_by(aktiv=True).order_by(Tank.id).all()
        return render_template('tanks.html', tank_liste=tank_liste)

    @app.route('/tanks/neu', methods=['GET', 'POST'])
    def tank_neu():
        db = get_db()
        zaehler_liste = db.query(Zaehler).filter_by(aktiv=True).order_by(Zaehler.id).all()
        if request.method == 'POST':
            lpc_str = request.form.get('liter_pro_cm', '').replace(',', '.')
            try:
                lpc = float(lpc_str)
                if lpc <= 0:
                    raise ValueError
            except ValueError:
                flash('Liter/cm muss eine positive Zahl sein.', 'danger')
                return redirect(url_for('tank_neu'))

            t = Tank(
                name=request.form['name'].strip(),
                typ=request.form['typ'],
                farbe=request.form.get('farbe', '#6f42c1'),
                liter_pro_cm=lpc,
                aktiv='aktiv' in request.form,
            )
            for field in ['hoehe_mm', 'durchmesser_mm', 'laenge_mm', 'breite_mm']:
                val = request.form.get(field, '').replace(',', '.')
                setattr(t, field, float(val) if val else None)

            kap = request.form.get('kapazitaet_liter', '').replace(',', '.')
            t.kapazitaet_liter = float(kap) if kap else None

            bh_id = request.form.get('betrst_zaehler_id', '')
            t.betrst_zaehler_id = int(bh_id) if bh_id else None

            db.add(t)
            db.commit()
            flash(f'Tank "{t.name}" angelegt.', 'success')
            return redirect(url_for('tanks'))

        return render_template('tank_form.html', tank=None,
                               zaehler_liste=zaehler_liste, titel='Neuer Tank')

    @app.route('/tanks/<int:tank_id>/bearbeiten', methods=['GET', 'POST'])
    def tank_bearbeiten(tank_id):
        db = get_db()
        t = db.get(Tank, tank_id)
        if not t:
            abort(404)
        zaehler_liste = db.query(Zaehler).filter_by(aktiv=True).order_by(Zaehler.id).all()

        if request.method == 'POST':
            lpc_str = request.form.get('liter_pro_cm', '').replace(',', '.')
            try:
                lpc = float(lpc_str)
                if lpc <= 0:
                    raise ValueError
            except ValueError:
                flash('Liter/cm muss eine positive Zahl sein.', 'danger')
                return redirect(url_for('tank_bearbeiten', tank_id=tank_id))

            t.name = request.form['name'].strip()
            t.typ = request.form['typ']
            t.farbe = request.form.get('farbe', '#6f42c1')
            t.liter_pro_cm = lpc
            t.aktiv = 'aktiv' in request.form

            for field in ['hoehe_mm', 'durchmesser_mm', 'laenge_mm', 'breite_mm']:
                val = request.form.get(field, '').replace(',', '.')
                setattr(t, field, float(val) if val else None)

            kap = request.form.get('kapazitaet_liter', '').replace(',', '.')
            t.kapazitaet_liter = float(kap) if kap else None

            bh_id = request.form.get('betrst_zaehler_id', '')
            t.betrst_zaehler_id = int(bh_id) if bh_id else None

            db.commit()
            flash(f'Tank "{t.name}" gespeichert.', 'success')
            return redirect(url_for('tanks'))

        return render_template('tank_form.html', tank=t,
                               zaehler_liste=zaehler_liste, titel='Tank bearbeiten')

    @app.route('/tanks/<int:tank_id>/loeschen', methods=['POST'])
    def tank_loeschen(tank_id):
        db = get_db()
        t = db.get(Tank, tank_id)
        if t:
            db.delete(t)
            db.commit()
            flash(f'Tank "{t.name}" gelöscht.', 'warning')
        return redirect(url_for('tanks'))

    @app.route('/tanks/<int:tank_id>/eintragen', methods=['GET', 'POST'])
    def tank_eintragen(tank_id):
        db = get_db()
        tank = db.get(Tank, tank_id)
        if not tank:
            abort(404)

        if request.method == 'POST':
            datum_str = request.form.get('datum', '')
            try:
                datum = date.fromisoformat(datum_str) if datum_str else date.today()
            except ValueError:
                datum = date.today()

            try:
                fuellstand_cm = float(request.form['fuellstand_cm'].replace(',', '.'))
                if fuellstand_cm < 0:
                    raise ValueError
            except ValueError:
                flash('Ungültiger Füllstand.', 'danger')
                return redirect(url_for('tank_eintragen', tank_id=tank_id))

            fuellstand_liter = round(fuellstand_cm * tank.liter_pro_cm, 1)

            bh_str = request.form.get('betriebsstunden', '').replace(',', '.')
            betriebsstunden = float(bh_str) if bh_str else None

            notiz = request.form.get('notiz', '').strip() or None

            db.add(TankAblesung(
                tank_id=tank_id,
                fuellstand_cm=fuellstand_cm,
                fuellstand_liter=fuellstand_liter,
                betriebsstunden=betriebsstunden,
                datum=datum,
                notiz=notiz,
            ))
            db.commit()
            flash(f'{fuellstand_cm} cm = {fuellstand_liter:.0f} L eingetragen.', 'success')
            return redirect(url_for('tanks'))

        letzter = tank.letzter_stand()
        # Letzten bekannten BH-Stand laden (Hinweis im Formular)
        letzter_bh = None
        if tank.betrst_zaehler_id:
            bh_zaehler = db.get(Zaehler, tank.betrst_zaehler_id)
            if bh_zaehler:
                letzter_bh = bh_zaehler.letzter_stand()

        return render_template('tank_eintragen.html', tank=tank, letzter=letzter,
                               letzter_bh=letzter_bh, heute=date.today().isoformat())

    @app.route('/tanks/<int:tank_id>/verlauf')
    def tank_verlauf(tank_id):
        db = get_db()
        tank = db.get(Tank, tank_id)
        if not tank:
            abort(404)

        # Aufsteigend sortieren für Verbrauchsberechnung
        ablesungen_asc = sorted(tank.ablesungen, key=lambda a: (a.datum, a.id))

        eintraege = []
        for i, a in enumerate(ablesungen_asc):
            verbrauch = None
            bh_diff = None
            lph = None
            if i > 0:
                prev = ablesungen_asc[i - 1]
                # Positiver Verbrauch = Füllstand gesunken (Öl verbraucht)
                verbrauch = round(prev.fuellstand_liter - a.fuellstand_liter, 1)
                if (a.betriebsstunden is not None and prev.betriebsstunden is not None):
                    bh_diff = round(a.betriebsstunden - prev.betriebsstunden, 1)
                    if bh_diff > 0 and verbrauch is not None and verbrauch > 0:
                        lph = round(verbrauch / bh_diff, 2)
            eintraege.append({
                'ablesung': a,
                'verbrauch': verbrauch,
                'bh_diff': bh_diff,
                'lph': lph,
            })

        eintraege.reverse()  # Neueste zuerst
        return render_template('tank_verlauf.html', tank=tank, eintraege=eintraege)

    @app.route('/tank-ablesung/<int:ablesung_id>/loeschen', methods=['POST'])
    def tank_ablesung_loeschen(ablesung_id):
        db = get_db()
        a = db.get(TankAblesung, ablesung_id)
        if a:
            tank_id = a.tank_id
            db.delete(a)
            db.commit()
            flash('Ablesung gelöscht.', 'warning')
            return redirect(url_for('tank_verlauf', tank_id=tank_id))
        abort(404)

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=5000, debug=False)
