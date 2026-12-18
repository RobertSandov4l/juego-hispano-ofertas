#!/usr/bin/env python3
"""Bot de ofertas Steam -> Discord (prueba en seco por defecto).
Lee ofertas destacadas de Steam (MX, español) y arma embeds de Discord.
Sin webhook configurado solo imprime los embeds que enviaría."""
import json, os, urllib.request
from datetime import datetime, timezone

CC = os.environ.get("STEAM_CC", "mx")
LANG = os.environ.get("STEAM_LANG", "spanish")
MIN_DISCOUNT = int(os.environ.get("MIN_DISCOUNT", "50"))
TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "")
HILOS = {
    "ofertas": "1583580910383792252",
    "gratis": "1583581052276842669",
    "eventos": "1583581197060284627",
    "estado": "1583581326135525406",
}
CHANNEL = HILOS["ofertas"]
ROLES = {
    "ofertas": "1583593093964365844",
    "gratis": "1583593107541200946",
    "eventos": "1583593108812333117",
    "estado": "1583593114113810566",
}

def mencion(seccion):
    return {"content": f"<@&{ROLES[seccion]}>",
            "allowed_mentions": {"roles": [ROLES[seccion]]}}

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "JuegoHispanoBot/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def ofertas():
    data = fetch(f"https://store.steampowered.com/api/featuredcategories/?cc={CC}&l={LANG}")
    items = data.get("specials", {}).get("items", [])
    vistos, out = set(), []
    for i in items:
        if i.get("discount_percent", 0) >= MIN_DISCOUNT and i["id"] not in vistos:
            vistos.add(i["id"]); out.append(i)
    return out

def detalles(appid):
    try:
        d = fetch(f"https://store.steampowered.com/api/appdetails?appids={appid}&cc={CC}&l={LANG}")
        return d.get(str(appid), {}).get("data", {})
    except Exception:
        return {}

def gratis():
    import re
    url = "https://store.steampowered.com/search/results/?query&start=0&count=50&specials=1&maxprice=free&json=1&cc=mx&l=spanish"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    d = json.load(urllib.request.urlopen(req, timeout=30))
    out = []
    for it in d.get("items", []):
        m = re.search(r"/apps/(\d+)/", it.get("logo", ""))
        if not m:
            continue
        appid = int(m.group(1))
        det = detalles(appid)
        if not det or det.get("type") != "game":
            continue
        po = det.get("price_overview") or {}
        if po.get("discount_percent") == 100 and str(po.get("final_formatted", "")).lower() in ("gratuito", "free", "gratis"):
            out.append({"id": appid, "name": det["name"], "discount_percent": 100,
                        "original_price": po.get("initial", 0), "final_price": 0,
                        "discount_expiration": None, "header_image": det.get("header_image", "")})
    return out


def embed(item, seccion="Ofertas"):
    gratis = item["discount_percent"] == 100
    det = detalles(item["id"])
    tipo = {"game": "Juego", "dlc": "DLC", "demo": "Demo"}.get(det.get("type"), "Juego")
    titulo_oferta = f"Gratis para conservar ({tipo})" if gratis else f"-{item['discount_percent']}% ({tipo})"
    fields = []
    if det.get("publishers"):
        fields.append({"name": "Editor", "value": ", ".join(det["publishers"]), "inline": False})
    if not gratis:
        fields.append({"name": "Precio", "value": f"~~${item['original_price']/100:,.2f}~~ ${item['final_price']/100:,.2f} MXN", "inline": False})
    if item.get("discount_expiration"):
        fin = datetime.fromtimestamp(item["discount_expiration"], tz=timezone.utc).strftime("%d/%m/%y")
        fields.append({"name": "La oferta termina", "value": fin, "inline": False})
    subs = [sub for g in det.get("package_groups", []) for sub in g.get("subs", [])]
    sub = min(subs, key=lambda x: x.get("price_in_cents_with_discount", 10**9), default=None)
    if sub:
        titulo_oferta += f" `!addlicense ASF s/{sub['packageid']}`"
    return {
        "author": {"name": f"Juego Hispano · {seccion}"},
        "title": item["name"],
        "url": f"https://store.steampowered.com/app/{item['id']}/",
        "description": f"**{titulo_oferta}**",
        "color": 0x7B2CBF,
        "thumbnail": {"url": item.get("large_capsule_image") or item.get("header_image", "")},
        "fields": fields,
    }

def eventos():
    d = fetch("https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=593110&count=20&maxlength=600")
    claves = ("sale", "fest", "rebajas", "festival")
    out = []
    for n in d.get("appnews", {}).get("newsitems", []):
        if any(c in n["title"].lower() for c in claves) and n["date"] > __import__("time").time() - 7*86400:
            out.append(n)
    return out

def imagen_evento(n):
    import re
    t = n["title"].lower()
    temporada = next((x for x in ("winter", "spring", "summer", "autumn") if x in t), None)
    if not temporada:
        return None
    import datetime
    for anio in (datetime.date.today().year, datetime.date.today().year - 1):
        try:
            req = urllib.request.Request(f"https://store.steampowered.com/sale/{temporada}{anio}",
                                         headers={"User-Agent": "Mozilla/5.0"})
            html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
            m = re.search(r'property="og:image" content="([^"]+)"', html)
            if m:
                return m.group(1)
        except Exception:
            pass
    return None

def embed_evento(n):
    e = {
        "author": {"name": "Juego Hispano · Eventos"},
        "title": n["title"],
        "url": n["url"],
        "description": n.get("contents", "")[:500],
        "color": 0x7B2CBF,
    }
    img = imagen_evento(n)
    if img:
        e["image"] = {"url": img}
    return e


def _responde(url):
    import time as _t
    for intento in range(2):
        try:
            t0 = _t.time()
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            ok = urllib.request.urlopen(req, timeout=20).status in (200, 301, 302)
            return ok, round(_t.time() - t0, 1)
        except Exception:
            if intento == 0:
                _t.sleep(5)
    return False, None

def estado_steam():
    servicios = {"Tienda": "https://store.steampowered.com/",
                 "Comunidad": "https://steamcommunity.com/",
                 "API": "https://api.steampowered.com/ISteamWebAPIUtil/GetServerInfo/v1/",
                 "Descargas": "https://api.steampowered.com/IContentServerDirectoryService/GetServersForSteamPipe/v1/?cell_id=0",
                 "Inicio de sesion": "https://login.steampowered.com/",
                 "Ayuda": "https://help.steampowered.com/"}
    resultado = {}
    for nombre, url in servicios.items():
        ok, seg = _responde(url)
        resultado[nombre] = ok and (seg is None or seg < 5)
    # Servidores de conexion (CM) por centro de datos
    try:
        import socket
        d = fetch("https://api.steampowered.com/ISteamDirectory/GetCMListForConnect/v1/?cmtype=websockets")
        por_dc = {}
        for srv in d["response"]["serverlist"]:
            por_dc.setdefault(srv["dc"], srv["endpoint"])
        for dc, endpoint in list(por_dc.items())[:10]:
            host, puerto = endpoint.rsplit(":", 1)
            ok = False
            for intento in range(2):
                try:
                    with socket.create_connection((host, int(puerto)), timeout=10):
                        ok = True
                    break
                except Exception:
                    pass
            resultado[f"Conexion {dc}"] = ok
    except Exception:
        pass
    return resultado

def main():
    try:
        historial = json.load(open("historial.json"))
    except Exception:
        historial = []
    vistos = {h["clave"] for h in historial}
    nuevas = []
    for i in ofertas():
        clave = f"oferta:{i['id']}:{i['discount_percent']}:{i.get('discount_expiration')}"
        if clave not in vistos:
            nuevas.append((clave, i))
    embeds = [embed(i) for _, i in nuevas]
    estado = estado_steam()
    principales = {k: v for k, v in estado.items() if not k.startswith("Conexion ")}
    caidos_ahora = sorted(k for k, v in principales.items() if not v)
    estado_clave = "estado:" + (",".join(caidos_ahora) if caidos_ahora else "ok")
    ultimo_estado = next((h["clave"] for h in reversed(historial) if h["clave"].startswith("estado:")), None)
    # Solo avisar al caer, y al recuperarse una sola vez tras una caida avisada
    cambio_estado = ultimo_estado is not None and estado_clave != ultimo_estado and (bool(caidos_ahora) or ultimo_estado != "estado:ok")
    eventos_nuevos = [(f"evento:{n['gid']}", n) for n in eventos() if f"evento:{n['gid']}" not in vistos]
    gratis_nuevos = []
    for i in gratis():
        clave = f"gratis:{i['id']}"
        if clave not in vistos:
            gratis_nuevos.append((clave, i))
    if not TOKEN:
        print(json.dumps({"ofertas": embeds, "gratis": [embed(i) for _, i in gratis_nuevos]}, ensure_ascii=False, indent=2))
        print(f"\n[prueba en seco] {len(embeds)} ofertas, {len(gratis_nuevos)} gratis, {len(eventos_nuevos)} eventos, nada publicado")
        return
    for e in embeds:
        body = json.dumps({**mencion("ofertas"), "embeds": [e]}).encode()
        req = urllib.request.Request(
            f"https://discord.com/api/v10/channels/{CHANNEL}/messages",
            data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bot {TOKEN}",
                     "User-Agent": "JuegoHispanoBot/0.1"})
        urllib.request.urlopen(req, timeout=30).read()
    for clave, i in gratis_nuevos:
        body = json.dumps({**mencion("gratis"), "embeds": [embed(i, "Gratis para conservar")]}).encode()
        req = urllib.request.Request(
            f"https://discord.com/api/v10/channels/{HILOS['gratis']}/messages",
            data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bot {TOKEN}",
                     "User-Agent": "JuegoHispanoBot/0.1"})
        urllib.request.urlopen(req, timeout=30).read()
    for clave, n in eventos_nuevos:
        body = json.dumps({**mencion("eventos"), "embeds": [embed_evento(n)]}).encode()
        req = urllib.request.Request(
            f"https://discord.com/api/v10/channels/{HILOS['eventos']}/messages",
            data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bot {TOKEN}",
                     "User-Agent": "JuegoHispanoBot/0.1"})
        urllib.request.urlopen(req, timeout=30).read()
    for clave, i in nuevas + gratis_nuevos:
        historial.append({"clave": clave, "juego": i["name"]})
    for clave, n in eventos_nuevos:
        historial.append({"clave": clave, "juego": n["title"]})
    if cambio_estado:
        caidos = caidos_ahora
        titulo = "Steam presenta fallas" if caidos else "Steam volvió a la normalidad"
        desc = ("Servicios con problemas: " + ", ".join(caidos)) if caidos else "Todos los servicios responden correctamente."
        e = {"author": {"name": "Juego Hispano · Estado de Steam"}, "title": titulo,
             "description": desc, "color": 0xE63946 if caidos else 0x2A9D8F}
        body = json.dumps({**mencion("estado"), "embeds": [e]}).encode()
        req = urllib.request.Request(
            f"https://discord.com/api/v10/channels/{HILOS['estado']}/messages",
            data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bot {TOKEN}",
                     "User-Agent": "JuegoHispanoBot/0.1"})
        urllib.request.urlopen(req, timeout=30).read()
    if estado_clave != ultimo_estado:
        historial.append({"clave": estado_clave, "juego": "Estado de Steam"})
    json.dump(historial, open("historial.json", "w"), ensure_ascii=False, indent=2)
    print(f"publicados {len(embeds)}")

if __name__ == "__main__":
    main()
