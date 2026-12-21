# CubiCal 1.6.4 imports collections.Iterator, removed in Python 3.10.
# Debian bullseye supplies Python 3.9 and a matching python3-casacore binary
# on both architectures. This older base is an era pin for a legacy tool;
# revisit it when CubiCal supports a maintained Python interpreter.
FROM debian:bullseye-slim
# Bullseye security packages have moved off the rolling mirror; use the
# archived final package set so apt indexes and .deb files stay in sync.
RUN sed -i 's@deb.debian.org/debian-security@archive.debian.org/debian-security@; s@deb.debian.org/debian@archive.debian.org/debian@; /bullseye-updates/d' /etc/apt/sources.list \
    && printf 'Acquire::Check-Valid-Until "false";\n' > /etc/apt/apt.conf.d/99archive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates python3 python3-pip python3-casacore python-is-python3 procps \
    build-essential python3-dev \
    && rm -rf /var/lib/apt/lists/*
ENV CC=gcc CXX=g++
RUN python3 -m pip install --no-cache-dir --upgrade 'pip<26'
# CubiCal predates NumPy 2; its source-built dependencies need a C compiler.
RUN python3 -m pip install --no-cache-dir --no-compile "numpy<2" cubical=={package_version}
# A real table operation catches a NumPy C API mismatch that import alone misses.
RUN python3 -c 'from casacore.tables import table, maketabdesc, makescacoldesc; from tempfile import TemporaryDirectory; d=TemporaryDirectory(); p=d.name+"/smoke"; t=table(p, tabledesc=maketabdesc(makescacoldesc("x", 0.0)), nrow=1, readonly=False, ack=False); t.putcell("x", 0, 1.0); t.close(); t=table(p, ack=False); assert t.getcell("x", 0) == 1.0; t.close(); d.cleanup()'
# CubiCal asks numba for its "safe" threading layer, which only TBB provides.
# Without it CubiCal drops to 1 thread per solver worker. numba's tbbpool needs
# libtbb.so.12 with TBB >= 2021.6; the pip wheel puts it in /usr/local/lib,
# which ldconfig must index before numba can dlopen it. numba's aarch64 wheels
# ship no tbbpool at all, so arm64 keeps CubiCal's 1-thread fallback.
ARG TARGETARCH
RUN if [ "$TARGETARCH" = "amd64" ]; then \
        python3 -m pip install --no-cache-dir 'tbb==2021.13.1' && ldconfig \
        && python3 -c "import numba, numpy as np; numba.config.THREADING_LAYER='safe'; f=numba.njit(parallel=True)(lambda a, b: a + b); f(np.arange(5), np.arange(5)); assert numba.threading_layer() == 'tbb', numba.threading_layer()"; \
    fi
# Stimela-classic (CARACal 1.x) runs a cab as `python run.py` inside the image,
# and the cubical cab's run.py imports scabha 0.3 (which reads Stimela's CONFIG at
# import, so the check below only locates it) and needs the future-fstrings
# codec (scabha pulls it in). python-is-python3 above supplies `python`, and
# procps supplies the `free` that scabha runs on import.
RUN python3 -m pip install --no-cache-dir --no-compile 'scabha==0.3.2' \
    && python -c 'import importlib.util as u, future_fstrings; assert u.find_spec("scabha")'
RUN {cmd}
CMD {cmd}
