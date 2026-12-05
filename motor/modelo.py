"""Estructura común de un producto, venga de la tienda que venga."""
from dataclasses import dataclass, asdict
import hashlib
import re
import unicodedata


@dataclass
class Producto:
    tienda: str            # "Xtralife", "Eneba"...
    id_tienda: str         # id del producto en la fuente
    titulo: str
    precio: float          # precio actual en €
    url_afiliado: str      # enlace final con el tracking del programa
    precio_antes: float | None = None   # PVP / precio tachado que da la tienda
    imagen: str = ""
    categoria: str = ""
    plataforma: str = ""
    ean: str = ""
    cupon: str = ""        # código de descuento (posts a mano con /ali o /amazon)
    manual: bool = False   # publicado a mano desde el bot: ya salió en Telegram
    envio_rapido: bool = False  # AliExpress: llega en 5 días o menos (almacén en España/UE)
    envio_espana: bool = False  # AliExpress: se envía desde España (comprobado en la ficha)

    @property
    def clave(self) -> str:
        """Id estable y corto para la ficha y el /ir/."""
        base = f"{self.tienda}:{self.id_tienda}".encode()
        return hashlib.sha1(base).hexdigest()[:8]

    @property
    def slug(self) -> str:
        texto = unicodedata.normalize("NFKD", self.titulo).encode("ascii", "ignore").decode()
        texto = re.sub(r"[^a-zA-Z0-9]+", "-", texto).strip("-").lower()
        return f"{texto[:60].rstrip('-')}-{self.clave}"

    def a_dict(self) -> dict:
        d = asdict(self)
        d["clave"] = self.clave
        d["slug"] = self.slug
        return d
