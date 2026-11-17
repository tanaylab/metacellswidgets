metacellswidgets
================

Interactive figures of a metacells repository in Jupyter notebooks.

A form shows one of the figures of `metacellsgraphspy <https://github.com/tanaylab/metacellsgraphspy>`_. Its
``edit()`` method lets you pick the figure's parameters and select points in it. When you are done, it writes your
choices back into the notebook cell, so running the notebook again gives the same figure and the same selection.

Jupyter settings
----------------

The figure of a large graph (e.g., a heatmap of many metacells) sends about a megabyte to the browser. The Jupyter
server can compress what it sends, which makes such figures a few times smaller. This helps over a slow connection.
It is off by default. To turn it on, add this line to ``jupyter_server_config.py`` (in the directory which
``jupyter --config-dir`` prints, usually ``~/.jupyter``):

.. code-block:: python

    c.ServerApp.websocket_compression_options = {}

Or start Jupyter with ``--ServerApp.websocket_compression_options={}``. If someone else runs your Jupyter server (e.g.,
JupyterHub), ask them to set it.

License (MIT)
-------------

See ``LICENSE.rst``.
