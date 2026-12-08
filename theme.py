"""Colores, tipografía y formato local para la interfaz de Faustina Ramirez."""

BG = "#FAF8F5"
SURFACE = "#FFFFFF"
BORDER = "#E5DEC9"
BLUE = "#102A71"
RED = "#C81E1E"
GOLD = "#C58B2A"
TERRACOTTA = "#E05A1E"
TEXT = "#1E242B"
MUTED = "#58616B"
GREEN = "#26734D"
FONT = ("Segoe UI", 14)
FONT_SMALL = ("Segoe UI", 13)
FONT_LARGE = ("Segoe UI", 21, "bold")
FONT_TITLE = ("Segoe UI", 27, "bold")


def format_currency(cents: int) -> str:
    """Format integer centavos as Argentine pesos."""
    amount = abs(int(cents))
    whole, fraction = divmod(amount, 100)
    whole_text = f"{whole:,}".replace(",", ".")
    sign = "-" if cents < 0 else ""
    return f"{sign}$ {whole_text},{fraction:02d}"


def format_date(iso_date: str) -> str:
    from datetime import date

    return date.fromisoformat(iso_date).strftime("%d/%m/%Y")
