"""RT-05 (R5) data layer: organiser bundle loading, week utilities, taxonomy and store attribution.

Runtime dependencies are pandas and numpy only, so the weekly detector CLI stays light and offline.
No module in this package may contain literal feedback IDs, store IDs, issue IDs, dates or week
numbers: everything is derived from the files in the folder that holds ``--feedback``.
"""
