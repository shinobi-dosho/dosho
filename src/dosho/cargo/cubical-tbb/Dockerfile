# CubiCal 1.6.4 with DDFacet's existing Python 3.12 / NumPy 2 environment.
# Keep the original Python 3.9 CubiCal image available for existing users.
FROM {base_image}

# The DDFacet base installs casacore-data and supplies procps and patch.
# Require them explicitly so a future base change cannot silently drop them.
RUN dpkg-query -W -f='${{Status}}\n' casacore-data | grep -qx 'install ok installed' \
    && command -v free && command -v patch
# The base already provides DDFacet and Montblanc, including their compiled
# extensions. Retain the installed dependency versions when adding CubiCal.
RUN python -m pip freeze > /opt/cubical-constraints.txt \
    && python -m pip install --no-cache-dir -c /opt/cubical-constraints.txt \
        cubical=={package_version} scabha==0.3.2 future-fstrings \
    && python -m pip check
# Local compatibility changes for the pinned CubiCal and DDFacet releases.
# Apply them only in this child image; preserve the compiled dependencies.
COPY compat.patch /opt/cubical-compat.patch
RUN cd /opt/venv/lib/python3.12/site-packages && patch -p1 < /opt/cubical-compat.patch

ARG TARGETARCH
RUN if [ "$TARGETARCH" = "amd64" ]; then \
        python -m pip install --no-cache-dir 'tbb==2021.13.1' && ldconfig \
        && python -c "import numba, numpy as np; numba.config.THREADING_LAYER='safe'; f=numba.njit(parallel=True)(lambda a,b: a+b); f(np.arange(5), np.arange(5)); assert numba.threading_layer() == 'tbb', numba.threading_layer()"; \
    fi
# Explicit measures data path also covers the casacore manylinux wheel, which
# may use a different default data directory from Ubuntu's casacore libraries.
RUN data_dir=/var/lib/casacore/data \
    && if [ -d /opt/venv/lib/python3.12/site-packages/casacore/data/geodetic ]; then \
        data_dir=/opt/venv/lib/python3.12/site-packages/casacore/data; \
    fi \
    && printf 'measures.directory: %s\nmeasures.tai_utc.directory: /var/lib/casacore/data/geodetic\n' \
        "$data_dir" > /var/lib/casacore/.aipsrc
ENV CASAPATH=/var/lib/casacore
COPY smoke.py /opt/cubical-smoke.py
RUN python /opt/cubical-smoke.py
RUN {cmd}
CMD {cmd}
