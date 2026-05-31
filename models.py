from collections import defaultdict
from datetime import date
from types import SimpleNamespace

from sqlalchemy import Column, Integer, String, Float, Date, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship, DeclarativeBase
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


class Zaehler(Base):
    __tablename__ = 'zaehler'

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    einheit = Column(String(20), nullable=False, default='kWh')
    farbe = Column(String(7), nullable=False, default='#0d6efd')
    icon = Column(String(50), nullable=False, default='bi-speedometer2')
    aktiv = Column(Boolean, nullable=False, default=True)
    hat_tarife = Column(Boolean, nullable=False, default=False, server_default='0')
    ha_entity = Column(String(150), nullable=True)
    ha_entity_ht = Column(String(150), nullable=True)
    ha_entity_nt = Column(String(150), nullable=True)
    erstellt = Column(DateTime, server_default=func.now())

    ablesungen = relationship('Ablesung', back_populates='zaehler',
                              cascade='all, delete-orphan',
                              order_by='Ablesung.datum.desc()')

    def letzter_stand(self):
        if not self.ablesungen:
            return None
        if self.hat_tarife:
            latest_date = self.ablesungen[0].datum
            ht = next((a for a in self.ablesungen if a.datum == latest_date and a.tarif == 'HT'), None)
            nt = next((a for a in self.ablesungen if a.datum == latest_date and a.tarif == 'NT'), None)
            if ht and nt:
                return SimpleNamespace(datum=latest_date,
                                       wert=round(ht.wert + nt.wert, 3),
                                       ht=ht.wert, nt=nt.wert)
            return None
        return self.ablesungen[0]

    def monatsverbrauch(self):
        """Verbrauch im aktuellen Monat."""
        heute = date.today()
        monat_ablesungen = [
            a for a in self.ablesungen
            if a.datum.year == heute.year and a.datum.month == heute.month
        ]
        if self.hat_tarife:
            tages_summen = defaultdict(float)
            for a in monat_ablesungen:
                tages_summen[a.datum] += a.wert
            if len(tages_summen) < 2:
                return None
            dates = sorted(tages_summen.keys())
            return round(tages_summen[dates[-1]] - tages_summen[dates[0]], 3)
        else:
            if len(monat_ablesungen) < 2:
                return None
            return round(monat_ablesungen[0].wert - monat_ablesungen[-1].wert, 3)


class Ablesung(Base):
    __tablename__ = 'ablesung'

    id = Column(Integer, primary_key=True)
    zaehler_id = Column(Integer, ForeignKey('zaehler.id'), nullable=False)
    wert = Column(Float, nullable=False)
    datum = Column(Date, nullable=False, default=date.today)
    tarif = Column(String(5), nullable=True)   # 'HT', 'NT', oder None
    notiz = Column(Text, nullable=True)
    erstellt = Column(DateTime, server_default=func.now())

    zaehler = relationship('Zaehler', back_populates='ablesungen')


class Tank(Base):
    __tablename__ = 'tanks'

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    typ = Column(String(20), nullable=False, default='zylindrisch')  # 'zylindrisch' / 'eckig'
    farbe = Column(String(7), nullable=False, default='#6f42c1')

    # Abmessungen in mm (optional, für Anzeige und Rückberechnung)
    hoehe_mm = Column(Float, nullable=True)
    durchmesser_mm = Column(Float, nullable=True)   # nur zylindrisch
    laenge_mm = Column(Float, nullable=True)         # nur eckig
    breite_mm = Column(Float, nullable=True)         # nur eckig

    # Kern-Konfiguration: Liter pro cm Füllhöhe
    liter_pro_cm = Column(Float, nullable=False)

    # Gesamtkapazität (optional, für % Anzeige)
    kapazitaet_liter = Column(Float, nullable=True)

    # Kopplung mit Betriebsstunden-Zähler
    betrst_zaehler_id = Column(Integer, ForeignKey('zaehler.id'), nullable=True)

    # API / Sensor-Anbindung
    sensor_einheit = Column(String(20), nullable=True)
    sensor_modus = Column(String(20), nullable=True, default='fuellstand')  # 'fuellstand' / 'abstand'
    umrechnungsfaktor = Column(Float, nullable=True, default=0.1)
    ha_entity = Column(String(150), nullable=True)

    aktiv = Column(Boolean, nullable=False, default=True)
    erstellt = Column(DateTime, server_default=func.now())

    ablesungen = relationship('TankAblesung', back_populates='tank',
                              cascade='all, delete-orphan',
                              order_by='TankAblesung.datum.desc()')
    betrst_zaehler = relationship('Zaehler', foreign_keys=[betrst_zaehler_id])

    def letzter_stand(self):
        if not self.ablesungen:
            return None
        return self.ablesungen[0]

    def fuellstand_prozent(self):
        ls = self.letzter_stand()
        if ls is None or not self.kapazitaet_liter or self.kapazitaet_liter <= 0:
            return None
        return round(min(ls.fuellstand_liter / self.kapazitaet_liter * 100, 100), 1)

    def typ_label(self):
        return 'Zylindrisch' if self.typ == 'zylindrisch' else 'Eckig/Quader'


class TankAblesung(Base):
    __tablename__ = 'tank_ablesungen'

    id = Column(Integer, primary_key=True)
    tank_id = Column(Integer, ForeignKey('tanks.id'), nullable=False)
    fuellstand_cm = Column(Float, nullable=False)      # Eingabe in cm
    fuellstand_liter = Column(Float, nullable=False)   # berechnet
    betriebsstunden = Column(Float, nullable=True)     # optional, zum Zeitpunkt der Messung
    datum = Column(Date, nullable=False, default=date.today)
    notiz = Column(Text, nullable=True)
    erstellt = Column(DateTime, server_default=func.now())

    tank = relationship('Tank', back_populates='ablesungen')
