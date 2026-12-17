Running tools without containers
================================

Some clusters do not allow containers, or already have the tools that you need.
``dosho spack`` prepares an *environment* for each tool on such a system, from a
`Spack <https://spack.io>`_ build or from modules that are installed already.
Each tool has its own, so their dependencies cannot clash.

An environment is activated once, when it is made. What this changed is saved in
a file, and a framework reads that file to start the tool. Running a tool
therefore needs no shell, no Spack and no ``module`` command.

.. note::

   Stimela Ninja does not use these environments yet. A framework of your own
   can use them with :mod:`dosho.environments`.

Use modules that are installed already
--------------------------------------

Name the modules in the order in which you would load them. Use a shell with no
modules loaded:

.. code-block:: console

    $ module purge
    $ dosho spack capture WSCLEAN --root /shared/environments \
        --module ska-sdp-spack/2026.12.1 --module wsclean

``WSCLEAN`` is the name of the tool in ``images.yaml``. Dosho finds modules
through the ``MODULEPATH`` of your shell. It loads them in a clean shell, so
nothing else that you have activated is recorded.

Install a tool with Spack
-------------------------

Put ``spack`` on your ``PATH``, and run:

.. code-block:: console

    $ dosho spack build WSCLEAN --root /shared/environments --site site.yaml

This works for tools that have a ``spack:`` block in ``images.yaml``:

.. code-block:: yaml

    WSCLEAN:
      build:
        version: "3.6-idg-noble"
      spack:
        spec: "wsclean@3.6"

The version must be that of the image, as the cab describes that version.

``--site`` is a Spack configuration file for your cluster. Keep it with your
deployment, as it is not part of Dosho. The recipes are in
`dosho-spack <https://github.com/shinobi-dosho/dosho-spack>`_, whose README
gives the version of Spack's own ``builtin`` that they are tested with. For
example:

.. code-block:: yaml

    packages:
      all:
        require: target=x86_64_v3
    repos:
      dosho:
        git: https://github.com/shinobi-dosho/dosho-spack.git
      builtin:
        tag: v2026.10.1
    config:
      install_tree:
        root: /shared/spack/store

Always set a target that all your nodes support. Spack otherwise builds for the
CPU of the machine that you run it on, and the tool can fail on other nodes.

To see what Dosho gives to Spack, run ``dosho spack export WSCLEAN``. This does
not need Spack.

Update a tool
-------------

Run the same command again. Each build has its own directory, and ``current``
points to the one to use:

.. code-block:: text

    /shared/environments/
      WSCLEAN/
        a5e53cc715b9/
          environment.json
          spack.lock
          spack.yaml
          view/
        current -> a5e53cc715b9

``current`` moves only after the tool has started without an error. The old
directory stays as it was, so jobs that use it can finish. Dosho never removes
one: delete it yourself when no job needs it.

Anyone who can write to the root directory decides what your pipelines run. Give
write access only to the people who maintain it.

Use an environment in a framework
---------------------------------

.. code-block:: python

    import os
    import subprocess

    from dosho.environments import load, locate

    environment = load(locate("/shared/environments", "WSCLEAN"))
    environment.check()
    command = environment.find_command("wsclean")
    if command is None:
        raise RuntimeError("wsclean is not in its environment")
    subprocess.run([command, "--version"], env=environment.apply(os.environ), check=True)

Four things to take care of:

- Call ``locate`` once for each run, and keep the result. An update during the
  run then has no effect on it.
- ``find_command`` gives None if the environment does not have the command. Stop
  there, rather than using a tool of the same name on the host.
- Store ``environment.identity`` and ``environment.software`` with your results.
  The identity changes when the environment does, so use it in cache keys too.
- Do not describe such a run as pinned. Spack can use a compiler and libraries of
  the system, which ``software["externals"]`` lists, and they can change.

See :doc:`../api/index` for the whole interface.
