import sjoelbak


def test_playing_field_is_never_cut():
    p = sjoelbak.build()
    field = sjoelbak.field(p)
    assert abs((p["bottom"] & field).volume - field.volume) < 1e-6
    for k, part in p.items():
        if k != "bottom":
            assert (part & field).volume < 1e-6, k
