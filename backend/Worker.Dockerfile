FROM python:3.8-slim-bullseye AS synthseg
WORKDIR /opt/SynthSeg
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements_python3.8.txt /tmp/requirements.txt
RUN sed -i 's/^tensorflow-gpu==2.2.0$/tensorflow==2.2.0/' /tmp/requirements.txt \
    && pip install --no-cache-dir "pip<25.1" \
    && pip install --no-cache-dir -r /tmp/requirements.txt
COPY SynthSeg ./SynthSeg
COPY ext ./ext
COPY data ./data
COPY scripts/commands ./scripts/commands
COPY models ./models
COPY LICENSE.txt .
RUN mkdir /opt/synthlibs && cp -L /usr/lib/x86_64-linux-gnu/libffi.so.7 /usr/lib/x86_64-linux-gnu/libssl.so.1.1 /usr/lib/x86_64-linux-gnu/libcrypto.so.1.1 /opt/synthlibs/
RUN python -c "import tensorflow, keras, nibabel"

FROM api_image

ENV MRI_SYNTHSEG_COMMAND='["/opt/synthpy/bin/python3.8","/opt/SynthSeg/scripts/commands/SynthSeg_predict.py","--cpu","--threads","2"]' \
    LD_LIBRARY_PATH=/opt/synthpy/lib:/opt/synthlibs TF_CPP_MIN_LOG_LEVEL=2 MPLBACKEND=Agg
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY --from=synthseg /opt/synthlibs /opt/synthlibs
COPY --from=synthseg /usr/local /opt/synthpy
COPY --from=synthseg /opt/SynthSeg /opt/SynthSeg
RUN /opt/synthpy/bin/python3.8 /opt/SynthSeg/scripts/commands/SynthSeg_predict.py --help >/dev/null
USER mri
CMD ["celery", "-A", "app.tasks", "worker", "--loglevel=INFO"]

