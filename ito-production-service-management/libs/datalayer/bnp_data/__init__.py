"""bnp-data: the data layer shared by the applications of the kit. It reads each reference source (a table of a
database, an Excel or CSV file, an API) whatever its storage format, and loads it into the staging tables of the
application's database (bnp_data.staging). It knows nothing about the application; the application reads the staging
tables only. It travels as an exact copy in libs/datalayer/bnp_data (python -m bnp_data.sync), never edited there.

    app.py       the application that carries the copy: its folder and [tool.bnp-data] of its pyproject.toml

    readers.py   one reader per storage format (Excel, CSV, API, memory), chosen by a setting
    xlsx.py      an Excel workbook read as a stream, with the standard library only
    declared.py  a source declared by a file config/sources/<source>.txt: rows of any reader -> records
    loader.py    typed objects -> staging tables, with a load report (rows, rejects, origin)
    models.py    the functional models: one way to read a kind of data, whatever the sources that bring it
    registry.py  the sources known by the collection layer and run(): read + load in one call
    sync.py      the copy into an application, and its check
"""

__version__ = "0.18.0"
