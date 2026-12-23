"""Check the scientific runtime shared by both platforms."""

import codecs
import importlib.util
import math
from tempfile import TemporaryDirectory

import future_fstrings  # noqa: F401
from casacore.measures import measures
from casacore.tables import makescacoldesc, maketabdesc, table
from cubical.data_handler import import_montblanc
from cubical.degridder.DDFacetSim import DDFacetSim  # noqa: F401

assert importlib.util.find_spec("scabha")
assert codecs.lookup("future_fstrings")
with table("/var/lib/casacore/data/geodetic/TAI_UTC", ack=False) as leap_seconds:
    assert leap_seconds.nrows() > 0
montblanc, error = import_montblanc()
assert montblanc is not None, error

with TemporaryDirectory() as work:
    path = work + "/smoke"
    with table(path, tabledesc=maketabdesc(makescacoldesc("x", 0.0)), nrow=1, ack=False) as t:
        t.putcell("x", 0, 1.0)
    with table(path, ack=False) as t:
        assert t.getcell("x", 0) == 1.0

# Use the same UTC epoch / observatory frame / zenith conversion as CubiCal's
# parallactic machine. This requires the TAI_UTC measures table.
me = measures()
assert me.do_frame(me.epoch("UTC", "2020/01/01/00:00:00"))
assert me.do_frame(me.observatory("VLA"))
angle = me.posangle(me.direction("J2000", "180deg", "30deg"), me.direction("AZEL", "0deg", "90deg"))
assert math.isfinite(angle.get_value("rad"))
print("casacore parallactic angle:", angle)  # noqa: T201
