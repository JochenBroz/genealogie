"""Erzeugt die Import-JSON aus dem Transkript der Chronik Erwin Hoffmann.
Nur Nebenlinien, Ehen und Ergänzungen – direkte Ahnen (id = Kekulé 1–45)
werden per update ergänzt, niemals überschrieben."""
import json, re, sys

Q = "Chronik Erwin Hoffmann (Typoskript), Bild {}"
entries = []


def d(s):
    """'27.07.1883' → '1883-07-27'; '07.1883' → '1883-07'; '1883' bleibt;
    'ca. 1935' bleibt (→ estimated)."""
    if s is None: return None
    m = re.fullmatch(r'(\d{1,2})\.(\d{1,2})\.(\d{4})', s)
    if m: return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    m = re.fullmatch(r'(\d{1,2})\.(\d{4})', s)
    if m: return f"{m[2]}-{int(m[1]):02d}"
    return s


def add(ref, vorname, nachname, sex, bild, geb=None, geb_ort=None, tod=None,
        tod_ort=None, geburtsname=None, eltern=None, heirat=None, notiz=None,
        tod_notiz=None):
    e = {"action": "add", "ref": ref, "vorname": vorname, "sex": sex,
         "quelle": Q.format(bild)}
    if nachname: e["nachname"] = nachname
    if geburtsname: e["geburtsname"] = geburtsname
    if geb or geb_ort: e["geburt"] = {"datum": d(geb), "ort": geb_ort}
    if tod or tod_ort:
        e["tod"] = {"datum": d(tod), "ort": tod_ort}
        if tod_notiz: e["tod"]["notizen"] = tod_notiz
    if eltern: e["beziehungen"] = [{"typ": "kind_von", "eltern": eltern}]
    if heirat:
        hs = heirat if isinstance(heirat, list) else [heirat]
        e["heirat"] = [{k: (d(v) if k == "datum" else v) for k, v in h.items()} for h in hs]
    if notiz: e["notizen"] = notiz
    entries.append(e)
    return "@" + ref


def upd(pid, bild, **kw):
    e = {"action": "update", "person_id": pid, "quelle": Q.format(bild)}
    if "heirat" in kw:
        hs = kw.pop("heirat"); hs = hs if isinstance(hs, list) else [hs]
        e["heirat"] = [{k: (d(v) if k == "datum" else v) for k, v in h.items()} for h in hs]
    if "tod" in kw:
        t = kw.pop("tod"); e["tod"] = {"datum": d(t[0]), "ort": t[1]}
    if "notiz" in kw: e["notizen_anhaengen"] = kw.pop("notiz")
    assert not kw, kw
    entries.append(e)


H = lambda partner, datum=None, ort=None, typ=None, notiz=None: {
    k: v for k, v in dict(partner_id=partner, datum=datum, ort=ort, typ=typ,
                          notizen=notiz).items() if v}

WBK, NK, WW = "Wiebelskirchen", "Neunkirchen", "Wellesweiler"

# ════════════════════════════════════════════════════════════════
# A) Direkte Ahnen – Ergänzungen (nur anhängen / fehlende Ereignisse)
# ════════════════════════════════════════════════════════════════
upd(2, "008", notiz="Beruf: Maschinenbau-Ingenieur (grad.) [Chronik Erwin Hoffmann, Bild 008]")
upd(3, "008", notiz="Beruf: Bürogehilfin [Chronik Erwin Hoffmann, Bild 008]")
upd(4, "012/017-024", notiz=(
    "Laut Chronik (eigener Lebenslauf, Bilder 017-024): 1921-1929 Verwaltungslehrling/-gehilfe "
    "Bürgermeisteramt Wiebelskirchen; 1931/32 Freiwilliger Arbeitsdienst/Artamane (Ostpreußen, "
    "Pommern); Pfadfinder-Feldmeister; ab 1933 FAD/NSAD/RAD (Verwalter, 1936 Feldmeister, zuletzt "
    "Oberstfeldmeister VW); 1942-45 Wehrmacht (Krim, Sewastopol, Ladogasee, Newel; 1.12.1944 "
    "Leutnant d.R.; EK II 26.11.1943); 6.5.1945 US-Gefangenschaft, Entlassung 27.6.1945; "
    "1945 Lanz AG Zweibrücken, 1946/47 Minensucher/Schachtmeister/Bauführer (Fa. Reinecke, "
    "Bergzabern), 1950-1966 Buchhalter bei Julius Hollemeyer. Familie 1945 nach Beutelsbach "
    "(Niederbayern) evakuiert."))
upd(5, "012", notiz="Beruf: Schneiderin [Chronik Erwin Hoffmann, Bild 012]")
upd(6, "045-049", notiz=(
    "Beruf: Bergmann; Wehrmacht 1936-1945 (Nachrichtenabteilung 12 Schwerin, N.A. 175, ab 1943 "
    "Feldgendarmerie-Abt. 531), zuletzt Oberschirrmeister; EK II 10.8.1942 [Chronik Erwin "
    "Hoffmann, Bilder 045-054, Wehrpass-Abschrift]"),
    heirat=H(7, "31.08.1940", NK))
upd(7, "055", notiz="1938/39 Arbeitsmaid im Reichsarbeitsdienst [Chronik Erwin Hoffmann, Bild 055]")
upd(8, "061/063-068", notiz=(
    "Beruf: Bergmann, Küster an der ev. Kirche Wiebelskirchen, Ersatzreservist; Mitbegründer "
    "Männergesangverein; Inf.-Rgt. 70 / 4. Komp. Inf.-Rgt. 60; verwundet im Priesterwald, "
    "gest. im Reservelazarett Landau (Granatsplitter am Hals), beerdigt 9.5.1915 Ehrenfriedhof "
    "Wiebelskirchen [Chronik Erwin Hoffmann, Bilder 061-068]"))
upd(9, "061", notiz=(
    "Gest. im Ev. Krankenhaus Neunkirchen (Chronik Bild 061; Sterbeort am 26.09.2026 von "
    "Wiebelskirchen auf Neunkirchen korrigiert). 2. Ehe mit Philipp Möll aus Hüffelsheim."))
upd(11, "070/071", notiz=(
    "Diskrepanz: Chronik nennt als Todesdatum 11.1.1971 (Bild 070), im Text aber 'im Jahre 1970' "
    "(Bild 071); DB-Wert 11.01.1970 beibehalten."))
upd(12, "094", notiz=(
    "Diskrepanz: Chronik (Bild 094, handschriftlich) nennt Heirat 'oo 15.10.1914 Boizenburg'; "
    "DB 15.08.1914 (Nothochzeit Mobilmachung) beibehalten."))
upd(13, "094", notiz=(
    "Diskrepanz: Chronik (Bild 094) nennt Geburt 21.12.1889 in 'Grenzlin-Hütte'; "
    "DB-Werte 14.12.1889 Krenzlin beibehalten (Entscheidung 26.09.2026, ungeklärt)."))
upd(19, "155/164", notiz=(
    "Geburtsjahr am 26.09.2026 von 1864 auf 1856 korrigiert nach Chronik Erwin Hoffmann (Bild 155); "
    "1864 hätte Heirat mit 13 Jahren (26.01.1878) bedeutet; Foto 'im 68. Lebensjahr' (Bild 164)."))
upd(21, "196", notiz=(
    "Diskrepanz: Chronik (Bild 196) nennt den Vornamen 'Margaretha' Mäsch und den Vater 'Johann "
    "Mesch (!)'; DB-Vorname Katharina beibehalten (Entscheidung 26.09.2026, ungeklärt)."))
upd(10, "070-071", notiz=(
    "Beruf: Hüttenarbeiter, Reservist Res.-Inf.-Rgt. 97; gest. im Feldlazarett "
    "'Biedersdorf' (evtl. Biedesdorf/Beidersdorf bei Dieuze oder Steinbiedersdorf); "
    "beerdigt linkes Massengrab Friedhof Mörchingen [Chronik Erwin Hoffmann, Bilder 070/071/197]"))
upd(12, "094", notiz="Beruf: Schlosser, Seemann [Chronik Erwin Hoffmann, Bild 094]")
upd(14, "101-103", notiz=(
    "Beruf: Bergmann (ab 21.4.1909 Grube Heinitz, 1914 Lehrhauer I. Kl.), 1914-1918 Soldat, "
    "EK II. Trauung 3.4.1915 in der Methodistenkirche Neunkirchen, Zeugen Fritz Brenner und "
    "Peter Morsch [Chronik Erwin Hoffmann, Bilder 101-103, Knappschaftsbuch/Bibel]"))
upd(16, "115/116", notiz=(
    "Beruf: Schuhmacher und Küster; 1873 beim 9. Husarenregiment in Trier "
    "[Chronik Erwin Hoffmann, Bilder 115/116]"))
upd(18, "155-161", notiz=(
    "Beruf: Bergmann (Kohlwald, Annaschacht) und Bauer; genannt 'Frühe Johann'; "
    "Haus Neunkircher Str. 12 (Reichsstr. 12) Wiebelskirchen; 1906 Uhr für 40 Jahre Dienst; "
    "Goldene Hochzeit 26.1.1928; Nachlass 1930: 7.631,95 GM "
    "[Chronik Erwin Hoffmann, Bilder 155-162, 193-195]"))
upd(20, "196", notiz="Beruf: Hüttenarbeiter; Geburt beurkundet Wiebelskirchen 82/1853 [Chronik Erwin Hoffmann, Bild 196]")

# Günther, jüngerer Bruder von Erwin (Kind von 8+9)
add("guenther_h", "Günther", "Hoffmann", "M", "063/066", geb="ca. 1914", geb_ort=WBK,
    tod="14.08.1914", tod_ort=WBK, eltern=[8, 9],
    notiz="Starb ½ Jahr alt an Herzschlag, 4 Tage vor der Entlassung des Vaters am 18.8.1914 "
          "(Bild 063); auf Familienfoto 2.8.1914 (Bild 066). Todesdatum aus dem Text errechnet.")
# Mina Schild (9), 2. Ehe
add("moell", "Philipp", "Möll", "M", "061/195", geb_ort=None,
    heirat=H(9), notiz="Aus Hüffelsheim; 2. Ehemann von Mina Schild verw. Hoffmann (Bild 061, 195 Nr. 37)")

# ════════════════════════════════════════════════════════════════
# B) Kuckfitz – Geschwister von Karl (6), Kinder von 12+13
# ════════════════════════════════════════════════════════════════
KF = [12, 13]
add("maerkel", "Stanislaus", "Märkel", "M", "094", geb="23.09.1891", geb_ort="Hindenburg O.S.",
    notiz="Bergmann. '+ 13.02.74' in der Chronik steht hinter seinem Eintrag – vermutlich sein Todesdatum.")
add("wally", "Erna Maria", "Märkel", "F", "094", geburtsname="Kuckfitz", geb="31.07.1916",
    geb_ort="Hamburg-Uhlenhorst", eltern=KF, heirat=H("@maerkel"), notiz="Genannt Wally")
add("willi_k", "Wilhelm Heinrich", "Kuckfitz", "M", "094", geb="13.04.1920", geb_ort="Boizenburg",
    eltern=KF, notiz="Genannt Willi; Drehermeister. Handschriftlich am Rand: '+ 17.2.95' (Zuordnung unsicher).")
add("maelk", "Johanna Anneliese Hedwig Friedericke", "Kuckfitz", "F", "094", geburtsname="Mälk",
    geb="20.03.1920", geb_ort="Lüttenmark", heirat=H("@willi_k", "09.12.1950"))
add("helga_k", "Helga Hanna Hermine", "Jakobs", "F", "094/056", geburtsname="Kuckfitz",
    geb="01.03.1926", geb_ort="Hamburg-Finkenau", eltern=KF,
    notiz="Auf Bild 056 als Schwägerin von Ruth Commerçon genannt")
add("jakobs", "Günther", "Jakobs", "M", "094", geb="29.08.1928", geb_ort="Bell (Kr. Simmern)",
    heirat=H("@helga_k"))
add("uwe_j", "Uwe Reiner", "Jakobs", "M", "094", eltern=["@jakobs", "@helga_k"], notiz="Schlosser")
add("renita_j", "Renita Petra Elvera", "Jakobs", "F", "094", geb="27.01.1961",
    eltern=["@jakobs", "@helga_k"], notiz="Verkäuferin")
add("walter_k", "Walter Ernst Otto Max", "Kuckfitz", "M", "095", geb="21.05.1935",
    geb_ort="Granzin", eltern=KF,
    notiz="Landwirt, später Verkaufsfahrer; Geburtsort lt. Chronik 'Granzin Ausheim Nr. 7, Post Lüttenmark'")
add("wagner_g", "Gerda", "Kuckfitz", "F", "095", geburtsname="Wagner", geb="18.03.1944",
    geb_ort="Warthegau", heirat=H("@walter_k"), notiz="Buchhalterin")
add("joerg_k", "Jörg", "Kuckfitz", "M", "095", geb="23.12.1970", geb_ort="Wittbräuke",
    eltern=["@walter_k", "@wagner_g"])
add("santra_k", "Santra", "Kuckfitz", "F", "095", geb="10.06.1973", geb_ort="Wittbräuke",
    eltern=["@walter_k", "@wagner_g"])

# ════════════════════════════════════════════════════════════════
# C) Commerçon – Geschwister von Ruth (7), Kinder von 14+15
# ════════════════════════════════════════════════════════════════
CO = [14, 15]
add("else_c", "Else", "Arend", "F", "101", geburtsname="Commercon", geb="28.04.1915", geb_ort=NK, eltern=CO)
add("arend", "Hans", "Arend", "M", "101/109", heirat=H("@else_c"),
    notiz="In der Chronik mit + als verstorben gekennzeichnet")
add("georg_c", "Georg Samuel", "Commercon", "M", "101/110", geb="03.01.1922", eltern=CO,
    notiz="Kraftfahrer; zweiter Vorname 'Samuel' nur auf Bild 107/110")
add("stiebitz", "Marianne", "Commercon", "F", "101/110", geburtsname="Stiebitz", heirat=H("@georg_c"))
add("inge_c", "Ingeborg", "Journaux", "F", "101/112", geburtsname="Commercon", geb="20.02.1925",
    geb_ort=NK, eltern=CO, notiz="Genannt Inge; lebte in Fougères (Bretagne)")
add("journaux", "Yvon", "Journaux", "M", "101/113", heirat=H("@inge_c"), notiz="Aus Fougères, Bretagne")
add("margot_c", "Margot", "Spengler", "F", "101/111", geburtsname="Commercon", geb="18.05.1928",
    geb_ort=NK, eltern=CO)
add("spengler", "Arno", "Spengler", "M", "101/111", heirat=H("@margot_c"))
add("dieter_c", "Dieter", "Commercon", "M", "101/114", geb="14.09.1938", geb_ort=NK, eltern=CO,
    notiz="Gärtnermeister")
add("lehmann_m", "Marliese", "Commercon", "F", "101/114", geburtsname="Lehmann", heirat=H("@dieter_c"))

# ════════════════════════════════════════════════════════════════
# D) Hoffmann – Geschwister von Karl (8), Kinder von 16+17
# ════════════════════════════════════════════════════════════════
HO = [16, 17]
# Berta
add("berta_h", "Berta", "Volz", "F", "121", geburtsname="Hoffmann", geb="27.07.1883", geb_ort=WBK,
    tod="01.06.1958", eltern=HO)
add("volz_fritz", "Fritz", "Volz", "M", "121/125", geb="16.07.1883", geb_ort=WBK,
    tod="08.02.1939", tod_ort=WBK, heirat=H("@berta_h"),
    notiz="Kaufmann ('Schäfersch Fritz'), Textilhaus in Wiebelskirchen (1932 abgebrannt), Hausierhandel, "
          "Vorstand einer Bank, Vorsitzender Verein für Handel und Gewerbe")
add("volz_fritz_jr", "Fritz", "Volz", "M", "121/126", geb="23.01.1908", geb_ort=WBK,
    eltern=["@volz_fritz", "@berta_h"], notiz="Übernahm das Geschäft; später Konkurs; zog nach Spiesen")
add("kisch", "Luise", "Volz", "F", "121", geburtsname="Kisch", heirat=H("@volz_fritz_jr"),
    notiz="Aus St. Arnual")
add("volz_fritz3", "Fritz", "Volz", "M", "121", eltern=["@volz_fritz_jr", "@kisch"])
add("volz_marliese", "Marliese", "Volz", "F", "121", eltern=["@volz_fritz_jr", "@kisch"])
add("volz_guenther", "Günther", "Volz", "M", "121/127/128", tod="12.11.1971", tod_ort=WW,
    eltern=["@volz_fritz", "@berta_h"],
    notiz="Berufssoldat (Leutnant, Nachrichteneinheit); nach 1945 Bierniederlage (Donnerbräu), "
          "Buchhalter bei Schwager Willi Tschofen")
add("moehringer", "Franziska", "Volz", "F", "121", geburtsname="Möhringer", heirat=H("@volz_guenther"))
add("volz_gisela", "Gisela", "Volz", "F", "121", eltern=["@volz_guenther", "@moehringer"])
add("volz_renate", "Renate", "Volz", "F", "121", eltern=["@volz_guenther", "@moehringer"])
# Richard
add("richard_h", "Richard", "Hoffmann", "M", "128/129/130", geb="18.01.1886", geb_ort=WBK, eltern=HO,
    notiz="Bergmann, Sozialdemokrat; übernahm das väterliche Haus Römerstr. 3")
add("amalie_k", "Amalie", "Hoffmann", "F", "128/129", geburtsname="Keßler", heirat=H("@richard_h"),
    notiz="Aus der Keßler-Linie der Sippe Schild")
add("kurt_h", "Kurt", "Hoffmann", "M", "128/015", eltern=["@richard_h", "@amalie_k"],
    notiz="Kaufmann; in Russland vermisst")
add("baeuer_k", "Kläre", "Hoffmann", "F", "128", geburtsname="Bauer", heirat=H("@kurt_h"),
    notiz="Aus Neunkirchen")
add("rita_h", "Rita", "Keller", "F", "128", geburtsname="Hoffmann", eltern=["@kurt_h", "@baeuer_k"])
add("keller_g", "Gustav", "Keller", "M", "128", geb="23.08.1935", tod="29.08.1978",
    heirat=H("@rita_h"),
    notiz="Randnotiz 'Y 23.08.1935 + 29.08.1978 Gerüstabsturz' – Zuordnung zu Gustav (statt Rita) wahrscheinlich, nicht sicher")
# Emma
add("emma_h", "Emma", "Mohr", "F", "128/131/132", geburtsname="Hoffmann", geb="02.03.1888",
    geb_ort=WBK, eltern=HO)
add("mohr_karl", "Karl Benjamin", "Mohr", "M", "128", heirat=H("@emma_h", "11.05.1907", WBK),
    notiz="Hüttenarbeiter aus Neunkirchen")
add("erich_m", "Erich", "Mohr", "M", "128/133/015", geb="02.09.1907", geb_ort=WBK,
    tod="17.09.1978", eltern=["@mohr_karl", "@emma_h"],
    notiz="Hüttenbeamter/Lohnbuchhalter in Homburg; Todesdatum aus Randnotiz")
add("backes", "Elfriede", "Mohr", "F", "128", geburtsname="Backes", heirat=H("@erich_m"),
    notiz="Vom Kohlhof")
add("hansjuergen_m", "Hans Jürgen", "Mohr", "M", "133", geb="04.07.1941", tod="16.04.1946",
    tod_ort="Mittelbexbach", eltern=["@erich_m", "@backes"],
    notiz="Von unbekanntem Radfahrer angefahren (Verkehrsunfall Bahnhofstraße Höcherberg-Mittelbexbach)")
add("gertrud_m", "Gertrud", "Volz", "F", "128/134", geburtsname="Mohr", geb="30.07.1910",
    geb_ort=WBK, eltern=["@mohr_karl", "@emma_h"])
add("volz_fritz1910", "Fritz", "Volz", "M", "128", geb="11.10.1910", tod="14.12.1959",
    heirat=H("@gertrud_m", "13.05.1939"))
add("volz_fritz1939", "Fritz", "Volz", "M", "135", geb="07.10.1939",
    eltern=["@volz_fritz1910", "@gertrud_m"], notiz="Stadtverwaltungsbeamter")
add("elke_h", "Elke", "Volz", "F", "135", geburtsname="Hoffmann", heirat=H("@volz_fritz1939"))
add("sigrid_v", "Sigrid", "Schneider", "F", "135", geburtsname="Volz", geb="31.10.1943",
    eltern=["@volz_fritz1910", "@gertrud_m"])
add("schneider_h", "Hartwig", "Schneider", "M", "135", geb="15.10.1939", heirat=H("@sigrid_v"))
add("jensuwe", "Jens Uwe", "Schneider", "M", "135", geb="04.04.1975",
    eltern=["@schneider_h", "@sigrid_v"])
add("else_m", "Else", "Burck", "F", "131/135", geburtsname="Mohr", geb="05.02.1912", geb_ort=WBK,
    eltern=["@mohr_karl", "@emma_h"], notiz="Wohnt in Darmstadt")
add("burck_h1908", "Heinrich", "Burck", "M", "135", geb="17.10.1908", geb_ort="Darmstadt",
    heirat=H("@else_m", "08.1936", WBK, notiz="Tag im Typoskript nicht angegeben"),
    notiz="Verwandt mit dem gleichnamigen Ehemann von Anna Hoffmann")
add("renate_b", "Renate", "Burck", "F", "135", eltern=["@burck_h1908", "@else_m"])
add("ursula_b", "Ursula", "Burck", "F", "135", eltern=["@burck_h1908", "@else_m"])
# Anna
add("anna_h", "Anna", "Burck", "F", "135/136/137", geburtsname="Hoffmann", geb="24.09.1890",
    geb_ort=WBK, eltern=HO, notiz="Tag '24' im Typoskript überschrieben (evtl. 14). Begraben 02.09.1969 in Darmstadt.")
add("burck_h", "Heinrich", "Burck", "M", "135/137", heirat=H("@anna_h"),
    notiz="Kaufmann, später städtischer Angestellter (Darmstadt); verstorben")
add("hans_h1908", "Hans", "Hoffmann", "M", "135/015/138", geb="03.10.1908", geb_ort=WBK,
    eltern=["@anna_h"], notiz="Voreheliches Kind von Anna Hoffmann")
add("guenther_b", "Günther", "Burck", "M", "135", tod="20.12.1977", tod_ort="Darmstadt",
    eltern=["@burck_h", "@anna_h"],
    notiz="Lange in Amerika; Herzinfarkt. Ein Sohn diente in der US-Armee (Vietnam), querschnittgelähmt, beerdigt in Darmstadt.")
add("werner_b", "Werner", "Burck", "M", "135", eltern=["@burck_h", "@anna_h"],
    notiz="Mit seiner Frau nach Amerika ausgewandert; 5 Kinder")
# Robert
add("robert_h", "Robert", "Hoffmann", "M", "135/139/140", geb="07.03.1892", geb_ort=WBK,
    tod="08.07.1971", tod_ort="Schöningen", eltern=HO,
    notiz="Hüttenarbeiter; 1. Vorsitzender der Kriegsbeschädigten, Gründer der Arbeiterwohlfahrt in "
          "Wiebelskirchen (lt. Zeitung 1926) und nach 1945 in Schöningen; SPD; 1935 entlassen, "
          "1937/38 nach Schöningen verzogen")
add("rahm", "Minna", "Hoffmann", "F", "139/141", geburtsname="Rahm", geb="27.12.1893",
    tod="24.02.1980", tod_ort="Schöningen", heirat=H("@robert_h"),
    notiz="Schreibweise im Typoskript uneinheitlich: Rahm (Bild 139) / Ramm (Bild 141)")
add("heinz_h", "Heinz", "Hoffmann", "M", "141", eltern=["@robert_h", "@rahm"])
add("zoerner", "Anneliese", "Hoffmann", "F", "141", geburtsname="Zörner", heirat=H("@heinz_h"))
add("bernd_h", "Bernd", "Hoffmann", "M", "141/139", eltern=["@heinz_h", "@zoerner"],
    notiz="Braut: Hedwig Schlüter. Evtl. identisch mit 'Der Vetter Bernd Hoffmann' (Bild 041)")
add("wolfgang_h", "Wolfgang", "Hoffmann", "M", "141", eltern=["@heinz_h", "@zoerner"])
add("hottenrott", "Dagmar", "Hoffmann", "F", "141", geburtsname="Hottenrott", heirat=H("@wolfgang_h"))
add("thomas_h", "Thomas", "Hoffmann", "M", "141", eltern=["@wolfgang_h", "@hottenrott"])
add("robert_h2", "Robert", "Hoffmann", "M", "139/141", eltern=["@robert_h", "@rahm"],
    notiz="Bereits verstorben (wann, wo, wie unbekannt)")
# Otto
add("otto_h", "Otto", "Hoffmann", "M", "139/142", geb="07.10.1894", geb_ort=WBK,
    tod="10.11.1948", tod_ort=WBK, eltern=HO,
    notiz="Kaufmann, zuletzt Buchhalter; im Krieg Erfrierungen in Russland (Zehen amputiert)")
add("kreyscher", "Ella", "Hoffmann", "F", "139/143", geburtsname="Kreyscher", geb="20.02.1898",
    geb_ort="Herrensulzbach", heirat=H("@otto_h", "23.05.1919"))
add("inge_h", "Inge", "Lang", "F", "139/144", geburtsname="Hoffmann", geb="01.12.1922",
    geb_ort=WBK, eltern=["@otto_h", "@kreyscher"])
add("lang", "Hellmuth", "Lang", "M", "139/145", geb="09.07.1919", geb_ort="Breitenbach",
    heirat=H("@inge_h"), notiz="Bundesbahnobersekretär; kriegsbeschädigt (Beinamputation)")
add("brigitte_l", "Brigitte", "Braun", "F", "139/146", geburtsname="Lang", geb="08.04.1946",
    geb_ort=WBK, eltern=["@lang", "@inge_h"])
add("braun_d", "Dieter", "Braun", "M", "139/147", heirat=H("@brigitte_l"))
add("tanja_b", "Tanja", "Braun", "F", "146", geb="19.05.1979", eltern=["@braun_d", "@brigitte_l"])
# Ida
add("ida_h", "Ida", "Morbach", "F", "139/149", geburtsname="Hoffmann", geb="29.04.1896",
    geb_ort=WBK, tod="10.02.1962", tod_ort=NK, eltern=HO,
    notiz="Schreibweise des Ehenamens: Morbach (Bild 149) / Mohrbacher (Bild 139)")
add("morbach", "Jakob", "Morbach", "M", "149", geb="08.02.1894", geb_ort=NK, tod="22.05.1944",
    tod_ort=NK, heirat=H("@ida_h", "19.02.1921", NK), notiz="Bergmann (Bild 139: Hüttenarbeiter)")
add("liesel_m", "Lieselotte", "Ulrich", "F", "148/149/150", geburtsname="Morbach", geb="02.04.1924",
    geb_ort=NK, eltern=["@morbach", "@ida_h"], notiz="Genannt Liesel; wohnte später in Rohrbach bei St. Ingbert")
add("leibrock", "Hans", "Leibrock", "M", "149/150", geb="15.11.1921", tod="11.05.1959", tod_ort=NK,
    heirat=H("@liesel_m", "16.08.1952", NK), notiz="Lohnbuchhalter Neunkircher Eisenwerk")
add("ulrich_edwin", "Edwin", "Ulrich", "M", "149", geb="23.07.1911", tod="29.02.1972", tod_ort=WBK,
    heirat=H("@liesel_m", "02.04.1966", WBK), notiz="Eisenbahn-Obersekretär")
add("gerhard_l", "Gerhard", None, "M", "148/150", geb="12.11.1945", geb_ort=NK,
    eltern=["@liesel_m"], notiz="Unehelicher Sohn von Liesel Morbach (Bild 148); Systemanalytiker. Nachname nicht angegeben.")
add("seebach", "Marion", None, "F", "150", geburtsname="Seebach", heirat=H("@gerhard_l"))
add("volker_l", "Volker", None, "M", "148/150", geb="13.02.1955", geb_ort=NK,
    eltern=["@leibrock", "@liesel_m"], notiz="Elektriker; Sohn aus der Ehe mit Hans Leibrock (Bild 148). Nachname nicht angegeben (vermutl. Leibrock).")
add("schneider_gab", "Gabriele", None, "F", "150", geburtsname="Schneider", heirat=H("@volker_l"))
# Max
add("max_h", "Max", "Hoffmann", "M", "148/151-153", geb="13.03.1900", geb_ort=WBK,
    tod="04.05.1933", tod_ort="Frankfurt am Main", eltern=HO,
    notiz="Kaufmann (Textilbranche) in Frankfurt; Sterbeort aus dem Kontext (arbeitete und wohnte in Frankfurt)")
add("hochhaus", "Anna Christine Elisabeth", "Hoffmann", "F", "153", geburtsname="Hochhaus",
    geb="09.06.1904", geb_ort="Frankfurt am Main", heirat=H("@max_h", "22.10.1926", "Frankfurt am Main"),
    notiz="Genannt Else (Bild 148: Elise); wohnte in Frankfurt/Main 60, Retelerstr. 23")
add("lilo_h", "Lieselotte", "Hoffmann", "F", "148/154", eltern=["@max_h", "@hochhaus"], notiz="Genannt Lilo")

# ════════════════════════════════════════════════════════════════
# E) Schild – Geschwister von Mina (9), Kinder von 18+19
# ════════════════════════════════════════════════════════════════
SC = [18, 19]
add("kath_s", "Katharina", "Zeiger", "F", "155/165/171", geburtsname="Schild", eltern=SC,
    notiz="Ältestes Kind; Blatt mit Geburtsdaten fehlt in der Fotoserie (zwischen Bild 170 und 171)")
add("zeiger", "Karl", "Zeiger", "M", "165/166/171", heirat=H("@kath_s"),
    notiz="Im 1. Weltkrieg Unteroffizier, Bahnhofswache Neunkirchen; Empfänger des Weihnachtsbriefs von Erwin Hoffmann vom 3.12.1915 (Bilder 167-170)")
ZE = ["@zeiger", "@kath_s"]
add("oskar_z", "Oskar", "Zeiger", "M", "171/173", geb="02.04.1896", geb_ort=WBK, tod="29.12.1937",
    tod_ort=WBK, eltern=ZE, notiz="Buchdrucker; 2 Kinder")
add("gerber", "Elise", "Zeiger", "F", "173/194", geburtsname="Gerber", heirat=H("@oskar_z", "24.12.1927"))
add("karl_z", "Karl", "Zeiger", "M", "173", geb="10.10.1898", geb_ort=WBK, tod="26.10.1973",
    tod_ort=WBK, eltern=ZE, notiz="Fördermaschinist Grube Heinitz")
add("harig", "Erna", "Zeiger", "F", "173", geburtsname="Harig", geb="23.12.1904", geb_ort=WBK,
    heirat=H("@karl_z", "13.03.1926", WBK))
add("helmut_z", "Helmut", "Zeiger", "M", "173", eltern=["@karl_z", "@harig"], notiz="Werkmeister bei Eberspächer")
add("groeninger", "Gertrud", "Zeiger", "F", "173", geburtsname="Gröninger", heirat=H("@helmut_z"))
add("friedrich_z", "Friedrich", "Zeiger", "M", "173", geb="23.01.1900", tod="02.06.1904",
    eltern=ZE, notiz="Gestorben an Hirnhautentzündung")
add("mina_z", "Mina", "Stoll", "F", "173", geburtsname="Zeiger", geb="03.06.1901", geb_ort=WBK, eltern=ZE)
add("stoll_w", "Wilhelm", "Stoll", "M", "173", geb="25.06.1899", geb_ort=WBK, tod_ort=WBK,
    heirat=H("@mina_z", "01.09.1922"), notiz="Bergmann")
add("heinz_s", "Heinz", "Stoll", "M", "173/194", geb="05.07.1927", geb_ort=WBK,
    eltern=["@stoll_w", "@mina_z"], notiz="Monteur")
add("richard_z", "Richard", "Zeiger", "M", "174", geb="25.04.1903", tod="27.10.1937", tod_ort=WBK,
    eltern=ZE, notiz="Kraftwagenfahrer beim Heinitzer Konsumverein; tödlich verunglückt (platzender Reifen)")
add("naumann", "Alma", "Zeiger", "F", "174", geburtsname="Naumann", geb="21.04.1905", geb_ort=WBK,
    heirat=H("@richard_z", "23.04.1927"))
add("ruth_z", "Ruth", "Sick", "F", "174", geburtsname="Zeiger", eltern=["@richard_z", "@naumann"],
    notiz="Verheiratet mit N. Sick, 3 Söhne")
# Luise Schild
add("luise_s", "Luise", "Müller", "F", "174", geburtsname="Schild", geb="10.11.1880", geb_ort=WBK,
    tod="20.01.1932", tod_ort=WBK, eltern=SC,
    notiz="Wuchs bei der Schwester ihrer Mutter (verh. mit Ludwig Kohler) auf und erbte deren Haus")
add("mueller_k", "Karl", "Müller", "M", "174/175/195", geb="07.01.1881", geb_ort=WBK, tod="06.05.1946",
    tod_ort="Bubach", heirat=H("@luise_s", "06.05.1904", WBK), notiz="Bergmann; genannt 'Haija'/'Heiah'")
add("irmgard_m", "Irmgard", "Schneider", "F", "174/176", geburtsname="Müller", geb="21.02.1906",
    geb_ort=WBK, eltern=["@mueller_k", "@luise_s"])
add("schneider_f", "Fritz", "Schneider", "M", "174/176", geb="03.12.1901", geb_ort=WBK,
    tod="11.04.1946", heirat=H("@irmgard_m", "07.11.1925", WBK),
    notiz="Gruben-Lohnbuchhalter; im März 1945 eingezogen, gestorben in russischer Gefangenschaft")
add("kurt_s", "Kurt", "Schneider", "M", "176/177", geb="29.06.1928", tod="28.05.1963", tod_ort=WBK,
    eltern=["@schneider_f", "@irmgard_m"], notiz="Versicherungsvertreter; geschieden, 1 Sohn")
add("alfred_m", "Alfred", "Müller", "M", "177", geb="17.04.1909", tod="21.07.1974", tod_ort=WBK,
    eltern=["@mueller_k", "@luise_s"], notiz="Kraftfahrer, später Versicherungsvertreter")
add("weyrich", "Herta", "Müller", "F", "177", geburtsname="Weyrich", heirat=H("@alfred_m"),
    notiz="Aus dem Ostertal")
add("christel_m", "Christel", "Müller", "F", "177", eltern=["@alfred_m", "@weyrich"])
# Johann Ludwig
add("jl_schild", "Johann Ludwig", "Schild", "M", "177-180", geb="09.03.1882", geb_ort=WBK,
    tod_ort="Völklingen", eltern=SC,
    notiz="Berufssoldat (Chevaulegers, Wachtmeister 7. Ulanen Saargemünd, 1906 Freiwilliger "
          "Deutsch-Südwestafrika, 1. Weltkrieg), dann Polizeibeamter in Berschweiler, "
          "Versicherungsvertreter; lebte zuletzt getrennt in Völklingen")
add("schmidt_m", "Maria", "Schild", "F", "178/180", geburtsname="Schmidt",
    heirat=H("@jl_schild", "17.11.1906", WBK))
add("johanna_s", "Johanna", "Becker", "F", "180", geburtsname="Schild", geb="12.07.1907", geb_ort=WBK,
    eltern=["@jl_schild", "@schmidt_m"])
add("becker_f", "Fritz", "Becker", "M", "180", geb="27.01.1904", geb_ort=WBK,
    heirat=H("@johanna_s", "09.1928", WBK), notiz="Betriebsmeister bei der Menesa")
add("hansotto_b", "Hans-Otto", "Becker", "M", "180", eltern=["@becker_f", "@johanna_s"],
    notiz="Betriebsmeister bei Menesa, jetzt Eberspächer")
add("hans_s", "Hans", "Schild", "M", "180/195", geb="13.05.1909", geb_ort=WBK,
    eltern=["@jl_schild", "@schmidt_m"],
    notiz="Bundesbahnoberverwaltungsrat; Technikum Aachen; 1. Ehe mit einer Frau aus Aachen (geschieden)")
add("gebhard", "Gretel", "Schild", "F", "180", geburtsname="Gebhard", heirat=H("@hans_s"))
# früh verstorbene Kinder
add("bertamina_s", "Berta Mina", "Schild", "M" if False else "F", "180", geb="10.07.1884",
    geb_ort=WBK, tod="06.01.1887", tod_ort=WBK, eltern=SC,
    notiz="Sterbejahr im Typoskript überschrieben (1887 wahrscheinlich); Leichentext Hebräer 11,16")
add("ferdinand_s", "Ferdinand", "Schild", "M", "180", geb="22.01.1886", geb_ort=WBK,
    tod="27.03.1886", tod_ort=WBK, eltern=SC)
add("friedrichkarl_s", "Friedrich Karl", "Schild", "M", "180", geb="22.11.1888", geb_ort=WBK,
    tod="19.03.1889", tod_ort=WBK, eltern=SC)
# Emma Schild
add("emma_s", "Emma", "Willie", "F", "180/181/184", geburtsname="Schild", geb="04.04.1890", geb_ort=WBK,
    tod="13.10.1956", tod_ort=NK, eltern=SC, notiz="Gestorben im Knappschaftskrankenhaus Neunkirchen")
add("willie_ph", "Philipp", "Willie", "M", "183/184", geb="05.07.1889", geb_ort=WBK,
    tod="24.06.1917", heirat=H("@emma_s", "02.1914"),
    notiz="Bergmann, katholisch; im 1. Weltkrieg in Frankreich tödlich verwundet, "
          "Ehrenfriedhof Wiebelskirchen. Familie Willie lt. Hansen (Ottweiler-Chronik S. 131/133) aus dem Bistum Genf.")
add("helene_w", "Helene", "Willie", "F", "184/014/183", geb="23.07.1914", geb_ort=WBK,
    tod="09.08.1919", tod_ort=WBK, eltern=["@willie_ph", "@emma_s"], notiz="Katholisch getauft")
# Maria Sophia
add("mariasophia_s", "Maria Sophia", "Ulrich", "F", "184/185/187", geburtsname="Schild",
    geb="06.05.1892", geb_ort=WBK, tod="24.10.1930", tod_ort=WBK, eltern=SC,
    notiz="Genannt Mariechen; Schneiderin. Trauerhaus Nikolausstraße 9 (Todesanzeige Bild 187)")
add("ulrich_karl", "Karl", "Ulrich", "M", "184/194", geb="08.08.1884", geb_ort=WW,
    tod_ort=NK, heirat=H("@mariasophia_s", "11.1919"),
    notiz="Fabrikarbeiter; Kriegskamerad von Friedrich (Wilhelm) Schild; gest. in den 1960er-Jahren in Neunkirchen")
add("rapp", "Gustav", "Rapp", "M", "184", geb="ca. 1890", geb_ort="Wörth",
    heirat=H("@mariasophia_s", typ="partnership"),
    notiz="Mutmaßlicher Vater von Lieselotte (eingeklebter Zettel, Bild 184)")
add("lotte_s", "Lieselotte", "Schön", "F", "184/189/014", geburtsname="Schild", geb="21.05.1911",
    geb_ort=WBK, eltern=["@rapp", "@mariasophia_s"],
    notiz="Später Namen Ulrich (Stiefvater Karl Ulrich); Zahnarzthelferin. Vater lt. Zettel mutmaßlich Gustav Rapp")
add("schoen_w", "Walter", "Schön", "M", "184/186", heirat=H("@lotte_s"), notiz="Installationsmeister aus Wiebelskirchen")
for r, v, s in [("schoen_marliese", "Marliese", "F"), ("schoen_wolfgang", "Wolfgang", "M"),
                ("schoen_gerhard", "Gerhard", "M")]:
    add(r, v, "Schön", s, "184", eltern=["@schoen_w", "@lotte_s"])
# Friedrich Wilhelm, Richard, Wilhelm
add("fw_schild", "Friedrich Wilhelm", "Schild", "M", "188/189", geb="11.05.1894", geb_ort=WBK,
    tod="1970", tod_ort=WBK, eltern=SC, notiz="Bergmann, im 1. Weltkrieg Unteroffizier; keine Kinder")
add("stuber", "Florine", "Schild", "F", "188/195", geburtsname="Stuber", heirat=H("@fw_schild"))
add("richard_s", "Richard", "Schild", "M", "188/190-192", geb="22.09.1896", geb_ort=WBK,
    tod="13.03.1976", tod_ort="Saarbrücken", eltern=SC,
    notiz="Oberrottenführer bei der Reichsbahn; keine Kinder; Sterbedatum handschriftlich ergänzt")
add("brueck", "Elise", "Schild", "F", "188/192", geburtsname="Brück", heirat=H("@richard_s", "1919"),
    notiz="Aus Neunkirchen; Heiratsjahr handschriftlich ergänzt")
add("wilhelm_s", "Wilhelm", "Schild", "M", "188/194", geb="07.06.1901", geb_ort=WBK,
    tod="29.09.1932", tod_ort=WBK, eltern=SC, notiz="Genannt Willi; Gelegenheitsarbeiter; keine Kinder")
add("roeder", "Emma", "Schild", "F", "188", geburtsname="Röder", heirat=H("@wilhelm_s", "20.09.1930"))
# Geschwister von Johann Schild (18) – Kinder von 36+37
add("jakob_s", "Jakob", "Schild", "M", "194", eltern=[36, 37],
    notiz="Älterer Bruder von Johann Schild (18), genannt 'Ecker-Onkel'")
add("elise_s", "Elise", "Frank", "F", "194", geburtsname="Schild", eltern=[36, 37],
    notiz="Jüngste Schwester von Johann Schild (18)")
add("elfriede_f", "Elfriede", "Frank", "F", "194", eltern=["@elise_s"])
add("jakob_f", "Jakob", "Frank", "M", "194", eltern=["@elise_s"])

# ════════════════════════════════════════════════════════════════
# F) Neufang – Geschwister von Hedwig (5), Kinder von 10+11
# ════════════════════════════════════════════════════════════════
NF = [10, 11]
add("alfred_n", "Alfred", "Neufang", "M", "078-080/086", geb="16.10.1909", geb_ort=WBK,
    tod="13.03.1977", tod_ort=NK, eltern=NF,
    notiz="Hüttenarbeiter, Schweißer, Fußball-Schiedsrichter (Ehrennadel in Gold 1.7.1968); "
          "bewohnte das Elternhaus Bergstr. 4. Geburtsdatum 4 Tage nach der Heirat der Eltern – so im Typoskript")
add("kohlbacher", "Emmi", "Neufang", "F", "078/081/086", geburtsname="Kohlbacher", geb="27.12.1912",
    geb_ort="Baltersbacherhof", heirat=H("@alfred_n"))
AN = ["@alfred_n", "@kohlbacher"]
add("hermann_n1934", "Hermann", "Neufang", "M", "081", geb="24.08.1934", tod="17.07.1979", eltern=AN)
add("biel", "Edith", "Neufang", "F", "081", geburtsname="Biel", heirat=H("@hermann_n1934"), notiz="Aus Neunkirchen")
for r, v, s in [("wolfgang_n", "Wolfgang", "M"), ("uwe_n", "Uwe", "M"), ("andrea_n", "Andrea", "F")]:
    add(r, v, "Neufang", s, "081", eltern=["@hermann_n1934", "@biel"])
add("christel_n", "Christel", "Neufang", "F", "081", geb="26.01.1937", eltern=AN)
add("heidemarie_n", "Heidemarie", "Müller", "F", "081", geburtsname="Neufang", geb="16.03.1942",
    eltern=AN, notiz="Genannt Heidi; Krankenschwester; Ehe mit N. Müller 1977 geschieden")
add("holger_m", "Holger", "Müller", "M", "081", eltern=["@heidemarie_n"])
add("frieda_n", "Frieda", "Engels", "F", "082/085/086", geburtsname="Neufang", geb="22.08.1913",
    geb_ort=WBK, eltern=NF, notiz="Genannt Friedchen; Verkäuferin")
add("michel_w", "Walter", "Michel", "M", "082/083/086", geb="25.02.1911", geb_ort=NK,
    tod="08.09.1944", tod_ort="Thielt", heirat=H("@frieda_n", "30.04.1937", NK),
    notiz="Kraftfahrer; Sohn von Oberpostschaffner Otto Michel und Katharina Weber (Neunkirchen); "
          "gefallen bei Thielt (Flandern), Soldatenfriedhof Lommel, Block 39, Grab 359")
add("ute_m", "Ute", "Stoll", "F", "084/086", geburtsname="Michel", eltern=["@michel_w", "@frieda_n"])
add("stoll_max", "Max", "Stoll", "M", "086", heirat=H("@ute_m"), notiz="Kraftfahrzeughandwerker in Neunkirchen")
for r, v in [("michael_st", "Michael"), ("uwe_st", "Uwe")]:
    add(r, v, "Stoll", "M", "086", eltern=["@stoll_max", "@ute_m"])
add("engels", "Hans", "Engels", "M", "085/086", heirat=H("@frieda_n"),
    notiz="Verwaltungsamtmann; Sohn von Metzgermeister Matz Engels (Neunkirchen); Witwer mit 2 Söhnen (Hans, Heinz)")
add("hermann_n1915", "Hermann", "Neufang", "M", "086-093", geb="15.04.1915", geb_ort=WBK,
    tod="1941", tod_ort="Kasepää (Peipussee)", eltern=NF,
    notiz="Malerhandwerk; Pfadfinder; RAD 3/277; SA-Wachstandarte 'Feldherrnhalle'; Unteroffizier 9./IR 272, "
          "EK II (Maginotlinie 1940); gefallen 1941 bei Kasepää am Peipussee (Kopfschuss, genaues Datum "
          "nicht angegeben, nach dem 26.7.1941). Taufpate von Gerd Hoffmann (12.12.1935).")

# ════════════════════════════════════════════════════════════════
# G) Neufang – Geschwister von Hermann (10), Kinder von 20+21
# ════════════════════════════════════════════════════════════════
NG = [20, 21]
add("friedrich_n", "Friedrich", "Neufang", "M", "196", geb="15.01.1874", eltern=NG,
    notiz="Geboren vor der Heirat der Eltern (21.2.1877) – so im Typoskript")
add("karl_n", "Karl", "Neufang", "M", "196", geb="07.09.1877", tod="14.05.1912", eltern=NG,
    notiz="Invalide, ledig")
add("hermann_n1878", "Hermann", "Neufang", "M", "196", geb="30.10.1878", tod="04.01.1881", eltern=NG)
add("jakob_n", "Jakob", "Neufang", "M", "196", geb="30.01.1880", eltern=NG)
add("wilhelmine_n", "Wilhelmine", "Müller", "F", "196/200", geburtsname="Neufang", geb="22.01.1882",
    eltern=NG)
add("mueller_w", "Wilhelm", "Müller", "M", "196/200", heirat=H("@wilhelmine_n"),
    notiz="Im 1. Weltkrieg Soldat, Schützenschnur (Bild 200)")
WM = ["@mueller_w", "@wilhelmine_n"]
add("sophie_m", "Sophie", "Bier", "F", "196", geburtsname="Müller", eltern=WM)
add("bier", "Adam", "Bier", "M", "196", heirat=H("@sophie_m"))
add("willi_m", "Willi", "Müller", "M", "196", eltern=WM, notiz="1973 Witwer geworden")
add("walter_m", "Walter", "Müller", "M", "196", eltern=WM,
    notiz="Schreiner, Berufssoldat (Reichswehr); kaufte in den 1960er-Jahren ein Haus in Südspanien, dort gestorben und begraben")
add("herta_m", "Herta", "Schonard", "F", "196", geburtsname="Müller", eltern=WM)
add("wilhelm_n", "Wilhelm", "Neufang", "M", "196/198/199", geb="13.09.1883", tod="15.08.1948",
    tod_ort="Merchweiler", eltern=NG,
    notiz="Bergmann, dann Gastwirt in Merchweiler; lebte in Wiebelskirchen, Lothringen, Höchen, Heiligenwald, Merchweiler")
add("schaefer_m", "Maria", "Neufang", "F", "198", geburtsname="Schäfer", geb="25.01.1886",
    geb_ort="Lautenbach", tod="15.02.1934", tod_ort="Merchweiler", heirat=H("@wilhelm_n"),
    notiz="Tochter von Ludwig Schäfer und Katharina Weber")
WN = ["@wilhelm_n", "@schaefer_m"]
add("herta_n", "Herta", "Kinzer", "F", "198", geburtsname="Neufang", geb="13.05.1906", tod="01.06.1935", eltern=WN)
add("kinzer", "Karl August", "Kinzer", "M", "198", geb="25.01.1899", tod="22.05.1967",
    tod_ort="Merchweiler", heirat=H("@herta_n"), notiz="Hauptwerkmeister der Deutschen Bundesbahn")
add("karlheinz_k", "Karl Heinz", "Kinzer", "M", "199", geb="ca. 1935", tod="14.10.1980",
    tod_ort="Merchweiler", eltern=["@kinzer", "@herta_n"], notiz="Starb im Alter von 45 Jahren")
add("erna_n", "Erna", "Busse", "F", "198", geburtsname="Neufang", geb="13.08.1907", tod="25.10.1977", eltern=WN)
add("busse", "Alois", "Busse", "M", "198", geb_ort="Merchweiler", tod_ort="Merchweiler",
    heirat=H("@erna_n"), notiz="Fuhrunternehmer")
add("otti_n", "Ottilie", "Prowald", "F", "197/198", geburtsname="Neufang", geb="10.11.1908", eltern=WN,
    notiz="Genannt Otti")
add("prowald", "Willi", "Prowald", "M", "198", geb_ort="Höchen", tod_ort="Merchweiler",
    heirat=H("@otti_n"), notiz="Grubenschlosser")
add("lydie_n", "Lydia", "Kinzer", "F", "197/198", geburtsname="Neufang", geb="22.08.1913", eltern=WN,
    heirat=H("@kinzer"), notiz="Genannt Lydie; heiratete den Witwer ihrer ältesten Schwester Herta")
add("anna_n", "Anna", "Neufang", "F", "197", geb="18.05.1886", tod="03.03.1887", eltern=NG)
add("august_n", "August", "Neufang", "M", "197", geb="01.05.1889", tod_ort=NK, eltern=NG,
    notiz="Hüttenarbeiter; 1 Sohn")
add("gross_l", "Lina", "Neufang", "F", "197", geburtsname="Groß", heirat=H("@august_n"), notiz="Aus Neunkirchen")
add("luise_n", "Luise", "Hirlemann", "F", "197", geburtsname="Neufang", geb="08.01.1891",
    tod="12.09.1970", eltern=NG)
add("hirlemann", "Adolf", "Hirlemann", "M", "197", heirat=H("@luise_n", "1910"), notiz="Aus Neunkirchen")
LH = ["@hirlemann", "@luise_n"]
add("martha_h", "Martha", "Gräßer", "F", "197", geburtsname="Hirlemann", geb="13.09.1911", eltern=LH)
add("graesser", "Otto", "Gräßer", "M", "197", geb="06.12.1907", geb_ort=WBK, heirat=H("@martha_h"),
    notiz="Hüttenarbeiter")
add("werner_g", "Werner", "Gräßer", "M", "197", eltern=["@graesser", "@martha_h"], notiz="Maschinenbau-Ingenieur (grad.)")
add("rosenkranz", "Karin", "Gräßer", "F", "197", geburtsname="Rosenkranz", heirat=H("@werner_g"))
add("dag_g", "Dag", "Gräßer", "M", "197", eltern=["@werner_g", "@rosenkranz"])
add("kurt_g", "Kurt", "Gräßer", "M", "197", eltern=["@graesser", "@martha_h"],
    notiz="Oberlehrer am Gymnasium Neunkirchen")
add("waldraut_s", "Waldraut", "Gräßer", "F", "197", geburtsname="Schild", heirat=H("@kurt_g"),
    notiz="Aus der Sippe Schild (Kekulé 36)")
add("jens_g", "Jens Christian", "Gräßer", "M", "197", eltern=["@kurt_g", "@waldraut_s"])
add("adolf_h", "Adolf", "Hirlemann", "M", "198", eltern=LH, notiz="Früh verstorben")
add("hedi_h", "Hedi", "Purper", "F", "198", geburtsname="Hirlemann", eltern=LH)
add("purper", "Walter", "Purper", "M", "198", heirat=H("@hedi_h"),
    notiz="Achatbohrer oder Achatschleifer aus Nohen bei Oberstein an der Nahe")
add("gustav_n", "Gustav", "Neufang", "M", "197", geb="08.08.1892", tod="11.03.1979", tod_ort="St. Avold",
    eltern=NG, notiz="Unteroffizier in St. Avold, blieb nach 1918 dort")
add("magdalaine", "Magdalaine", "Neufang", "F", "197", heirat=H("@gustav_n"), notiz="Aus St. Avold ('Tante Magdalaine')")
for r, v, n in [("gustav_n2", "Gustav", "Im 2. Weltkrieg französischer Soldat"),
                ("ewald_n", "Ewald", "Im 2. Weltkrieg deutscher Soldat"),
                ("hermann_n_sa", "Hermann", "Volkssturm"), ("franz_n", "Franz", None)]:
    add(r, v, "Neufang", "M", "197", eltern=["@gustav_n", "@magdalaine"], notiz=n)
add("eduard_n", "Eduard", "Neufang", "M", "197", geb="02.07.1894", tod="14.03.1895", eltern=NG)
add("charlotte_n", "Charlotte", "Schäffner", "F", "197", geburtsname="Neufang", geb="30.03.1896",
    tod="04.08.1968", eltern=NG)
add("schaeffner", "Karl", "Schäffner", "M", "197", geb="16.12.1891", tod="07.1941", tod_ort=WW,
    heirat=H("@charlotte_n"), notiz="Bergmann aus Wellesweiler")
CS = ["@schaeffner", "@charlotte_n"]
add("otto_s", "Otto", "Schäffner", "M", "197", geb="15.10.1916", geb_ort=WW, eltern=CS)
add("niehusen", "Ellen", "Schäffner", "F", "197", geburtsname="Niehusen", geb="01.11.1924",
    geb_ort="Mühl Rosin", heirat=H("@otto_s"), notiz="Geburtsort 'Mühlrosin bei Güstrow, Mecklenburg'")
add("gudrun_s", "Gudrun", "Braun", "F", "198", geburtsname="Schäffner", geb="27.08.1949",
    eltern=["@otto_s", "@niehusen"])
add("braun_t", "Thomas", "Braun", "M", "198", heirat=H("@gudrun_s"),
    notiz="Elektriker aus 'Markrenstett' (evtl. Markranstädt)")
add("holger_b", "Holger", "Braun", "M", "198", eltern=["@braun_t", "@gudrun_s"])
add("erich_s", "Erich", "Schäffner", "M", "198", geb="03.10.1919", geb_ort=WW, eltern=CS,
    notiz="Seit 1944 bei Thorn vermisst")
add("mueller_ruth", "Ruth", "Schäffner", "F", "198", geburtsname="Müller", heirat=H("@erich_s"),
    notiz="Aus Wiebelskirchen")
add("ingeborg_s", "Ingeborg", "Fritz", "F", "198", geburtsname="Schäffner", eltern=["@erich_s", "@mueller_ruth"])
add("fritz_h", "Herbert", "Fritz", "M", "198", heirat=H("@ingeborg_s"), notiz="Aus Wiebelskirchen")
add("ronald_f", "Ronald", "Fritz", "M", "198", eltern=["@fritz_h", "@ingeborg_s"])

# Hermann Neufang jun. als Taufpate: kein Taufereignis für Gerd vorhanden → nur Notiz (s.o.)

json.dump(entries, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(entries), "Einträge,",
      sum(e["action"] == "add" for e in entries), "neue Personen,",
      sum(e["action"] == "update" for e in entries), "Updates")
