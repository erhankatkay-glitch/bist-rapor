import pytest


@pytest.fixture(autouse=True)
def _vadeli_listesi_agsiz():
    """Testlerdeki uydurma coinler (X, XYZ) gerçek OKX / Hyperliquid sözleşme listesinde yok: CI'da ağ açıkken vadeli_var onları
    eler ve testler ağ durumuna bağlı kalırdı. Liste 'alınamadı' (None) sayılır → engel yok; vadeli_var'ın kendi testi ayrıca kurar."""
    try:
        import oto_sanal as OS
        eski = OS._VADELI.get("k", "yok"); OS._VADELI["k"] = None
        yield
        if eski == "yok": OS._VADELI.pop("k", None)
        else: OS._VADELI["k"] = eski
    except ImportError:
        yield
