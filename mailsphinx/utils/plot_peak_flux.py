from ..utils import build_html
from ..utils import config
from ..utils import filter_objects

import math
import os
import numpy as np
import pandas as pd
import matplotlib
import matplotlib.lines
import matplotlib.patches
import matplotlib.pyplot as plt

plt.rcParams['font.family'] = config.plot.font
plt.rcParams['font.size'] = config.plot.fontsize

# FONT SIZE SPECIFIC TO THE PEAK FLUX SCATTER PLOTS AND THEIR SHARED
# LEGEND, DELIBERATELY SMALLER THAN THE GLOBAL config.plot.fontsize (16)
# USED BY EVERY OTHER PLOT TYPE (contingency, advanced warning,
# probability). SCOPED VIA plt.rc_context() AROUND JUST THESE TWO
# FUNCTIONS' PLOTTING CODE SO IT DOES NOT AFFECT ANY OTHER PLOT OR
# CHANGE THE GLOBAL rcParams STATE.
PEAK_FLUX_FONTSIZE = 10
PEAK_FLUX_DPI = config.image.dpi * 2

# FORECASTS WHOSE PREDICTION WINDOW HAD NO OBSERVED EVENT ABOVE THE THRESHOLD. sphinxval LEAVES
# THE OBSERVED ONSET PEAK / MAX FLUX COLUMNS EMPTY FOR THESE (THEY ARE SET ONLY WHEN A FORECAST
# IS MATCHED TO AN OBSERVED SEP EVENT, match.py), SO THEIR x VALUE IS THE OBSERVED MAX FLUX IN
# THE PREDICTION WINDOW: THE SAME QUANTITY sphinxval USES FOR ITS "MAX FLUX IN PREDICTION
# WINDOW" METRICS, WHICH COMPARE EVERY FORECAST REGARDLESS OF MATCH STATUS.
OBS_WINDOW_MAX_COL = 'Observed Max Flux in Prediction Window'

# ONSET PEAK AND MAX FLUX ARE NO LONGER PLOTTED SEPARATELY: EACH PEAK FLUX PLOT SHOWS EVERY
# (PREDICTED, OBSERVED) PAIR BELOW, ALL WITH ONE MARKER.
PEAK_FLUX_PAIRS = (
    ('Predicted SEP Peak Intensity (Onset Peak)',   'Observed SEP Peak Intensity (Onset Peak)'),
    ('Predicted SEP Peak Intensity Max (Max Flux)', 'Observed SEP Peak Intensity Max (Max Flux)'),
)
PEAK_FLUX_MARKER = 'o'
RELEASE_PRED_COL = 'Predicted SEP Peak Intensity (Onset Peak)'


# DATA TYPE DEFINITIONS: (display_name, pred_col, obs_col, marker_key)
ONSET_PEAK = (
    'Onset Peak',
    'Predicted SEP Peak Intensity (Onset Peak)',
    'Observed SEP Peak Intensity (Onset Peak)',
    'Onset Peak',
)
MAX_FLUX = (
    'Max Flux',
    'Predicted SEP Peak Intensity Max (Max Flux)',
    'Observed SEP Peak Intensity Max (Max Flux)',
    'Max Flux',
)


def release_selections_dir():
    """WHERE run_sphinx.sh ACCUMULATES THE REleASE _mm_Max SELECTION CSVs:
    <CODE_DIR>/sphinxval/pushvivid_data/cumulative_release_selections.
    RESOLVED THE SAME WAY build_metrics._metrics_dir() RESOLVES cumulative_metrics
    (pipeline_config.CODE_DIR), FALLING BACK TO THE CODE DIRECTORY FOUR LEVELS ABOVE
    THIS FILE (<CODE_DIR>/mailsphinx/mailsphinx/utils/plot_peak_flux.py). THE OLD
    CODE WENT ONLY THREE LEVELS UP (<CODE_DIR>/mailsphinx/pushvivid_data/...), A
    DIRECTORY THAT DOES NOT EXIST, SO NO REleASE POINT WAS EVER PLOTTED."""
    import sys as _sys
    try:
        _sys.path.insert(0, '/data/SPHINX/code')
        import pipeline_config as _pc
        code_dir = _pc.CODE_DIR
    except Exception:
        code_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))))
    return os.path.join(code_dir, 'sphinxval', 'pushvivid_data', 'cumulative_release_selections')


def _release_file_prefix(marker_key):
    # peak_intensity_selections_*_mm_Max.csv     -> ONSET PEAK (OBS = ONSET PEAK)
    # peak_intensity_max_selections_*_mm_Max.csv -> MAX FLUX   (OBS = MAX FLUX)
    return 'peak_intensity_selections_' if marker_key == 'Onset Peak' else 'peak_intensity_max_selections_'


def load_release_selections(marker_key):
    """READ AND CONCATENATE EVERY REleASE SELECTION CSV FOR ONE DATA TYPE (ALL CHANNELS,
    ALL TIME). FILTER THE RESULT WITH filter_release_selections() BEFORE PLOTTING."""
    release_dir = release_selections_dir()
    prefix = _release_file_prefix(marker_key)
    if not os.path.isdir(release_dir):
        # SAY SO INSTEAD OF SILENTLY PLOTTING NO REleASE POINTS
        print(f'WARNING: REleASE selections directory not found: {release_dir}')
        return pd.DataFrame()
    frames = []
    for fname in sorted(os.listdir(release_dir)):
        if fname.startswith(prefix) and fname.endswith('_mm_Max.csv'):
            try:
                frames.append(pd.read_csv(os.path.join(release_dir, fname)))
            except Exception as e:
                print(f'WARNING: could not read {fname}: {e}')
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def filter_release_selections(release_df, energy_key, threshold_key, start=None, end=None):
    """KEEP ONLY ROWS FOR ONE CHANNEL (OBSERVED Energy Channel Key, MISMATCH SUFFIX
    STRIPPED AS IN build_model._norm_energy_key, AND Threshold Key), AND, IF GIVEN, WITH
    start <= Prediction Window Start < end. THE CSVs HAVE NO Forecast Issue Time (WHAT
    THE REST OF THE EMAIL USES FOR "THIS PERIOD"), SO Prediction Window Start STANDS IN."""
    if release_df.empty:
        return release_df
    keep = (release_df['Energy Channel Key'].astype(str).str.split('_min.', regex=False).str[0].eq(energy_key) &
            release_df['Threshold Key'].astype(str).eq(threshold_key))
    if start is not None or end is not None:
        pws = pd.to_datetime(release_df['Prediction Window Start'], utc=True, errors='coerce')
        if start is not None:
            keep &= pws >= pd.Timestamp(start)
        if end is not None:
            keep &= pws < pd.Timestamp(end)
    return release_df[keep]


def release_frames_for_plot(release_all, energy_key, threshold_key, start=None, end=None):
    """[(FILTERED REleASE ROWS, OBSERVED COLUMN), ...] FOR BOTH SELECTION FILE TYPES.
    release_all MAPS 'Onset Peak'/'Max Flux' TO load_release_selections() OUTPUT."""
    obs_cols = {'Onset Peak': 'Observed SEP Peak Intensity (Onset Peak)',
                'Max Flux':   'Observed SEP Peak Intensity Max (Max Flux)'}
    return [(filter_release_selections(release_all[k], energy_key, threshold_key, start, end), obs_cols[k])
            for k in ('Onset Peak', 'Max Flux')]


def build_category_colors(df):
    """ONE FIXED Model Category -> COLOR MAP FOR ALL PEAK FLUX PLOTS AND THEIR LEGENDS.
    BUILT ONCE FROM THE FULL df SO A CATEGORY HAS THE SAME COLOR IN EVERY CHANNEL,
    EVERY PERIOD AND THE LEGEND. CATEGORIES NOT IN df (E.G. A REleASE NAME FROM THE
    SELECTION CSVs) ARE ADDED ON FIRST USE BY _category_color() WITH THE NEXT INDEX."""
    cats = sorted(df['Model Category'].dropna().unique())
    return {cat: config.color.color_cycle[i % len(config.color.color_cycle)]
            for i, cat in enumerate(cats)}


def _category_color(category_colors, cat):
    # ADD UNKNOWN CATEGORIES AT THE NEXT INDEX INSTEAD OF SILENTLY REUSING INDEX 0
    if cat not in category_colors:
        n = len(category_colors)
        category_colors[cat] = config.color.color_cycle[n % len(config.color.color_cycle)]
    return category_colors[cat]


def _draw_points(ax, cat, x, y, category_colors, plotted_categories):
    """SCATTER ONE MODEL CATEGORY'S POINTS AND RECORD THE CATEGORY FOR THE LEGEND."""
    color = _category_color(category_colors, cat)
    # RECORD WHAT WAS ACTUALLY DRAWN SO THE LEGEND LISTS ONLY THESE
    if plotted_categories is not None:
        plotted_categories.add(cat)
    ax.scatter(x, y, s=config.plot.marker_size, color=color,
               marker=PEAK_FLUX_MARKER, facecolors='none', zorder=2)


def _scatter_pairs(ax, source_df, pred_col, obs_col, category_colors, plotted_categories,
                   is_release_src=False):
    """PLOT (OBSERVED, PREDICTED) PAIRS WHERE BOTH ARE POSITIVE. RETURNS True IF ANY WERE DRAWN."""
    group_col = 'Model Category' if not is_release_src else 'Model'
    if any(c not in source_df.columns for c in (group_col, pred_col, obs_col)):
        return False
    drew = False
    for group_key, group in source_df.groupby(group_col):
        grp = group[[pred_col, obs_col]].dropna()
        grp = grp[(grp[pred_col] > 0) & (grp[obs_col] > 0)]
        if len(grp) == 0:
            continue
        # FOR REleASE, DERIVE CATEGORY FROM MODEL NAME
        if is_release_src:
            cat, _ = filter_objects.extract_common_substring(group_key)
        else:
            cat = group_key
        _draw_points(ax, cat, grp[obs_col], grp[pred_col], category_colors, plotted_categories)
        drew = True
    return drew


def _scatter_below_threshold(ax, source_df, pred_col, threshold_flux, category_colors,
                             plotted_categories):
    """PLOT FORECASTS WITH NO OBSERVED EVENT (BOTH OBSERVED PEAK COLUMNS EMPTY) WHOSE WINDOW MAX
    STAYED UNDER THE THRESHOLD, AT x = OBSERVED MAX FLUX IN THE PREDICTION WINDOW; THEY FALL
    LEFT OF THE THRESHOLD LINE. REleASE IS NOT INCLUDED (ITS POINTS COME FROM THE SELECTION
    CSVs, WHICH HOLD ONLY EVENT PAIRS). RETURNS True IF ANY WERE DRAWN."""
    needed = [OBS_WINDOW_MAX_COL, 'Model Category', pred_col] + [o for _, o in PEAK_FLUX_PAIRS]
    if any(c not in source_df.columns for c in needed):
        return False
    keep = (source_df[PEAK_FLUX_PAIRS[0][1]].isna()
            & source_df[PEAK_FLUX_PAIRS[1][1]].isna()
            & (source_df[OBS_WINDOW_MAX_COL] > 0)
            & (source_df[OBS_WINDOW_MAX_COL] < threshold_flux)
            & (source_df[pred_col] > 0))
    drew = False
    for cat, grp in source_df[keep].groupby('Model Category'):
        _draw_points(ax, cat, grp[OBS_WINDOW_MAX_COL], grp[pred_col],
                     category_colors, plotted_categories)
        drew = True
    return drew


def plot_peak_flux_single(energy_channel_string, threshold_flux_string, df,
                          save, threshold_flux, period_label,
                          axis_min=None, axis_max=None,
                          convert_image_to_base64=False,
                          category_colors=None, plotted_categories=None,
                          release_dfs=None):
    """Plot every predicted vs. observed peak flux pair for one channel and period.
    ONSET PEAK AND MAX FLUX PAIRS SHARE ONE PLOT AND ONE MARKER (SEE PEAK_FLUX_PAIRS).
    NO LEGEND IS DRAWN so the plotting area is always a uniform square.
    Call build_peak_flux_legend() separately to produce a shared legend.

    Parameters
    ----------
    axis_min, axis_max : float or None
        Fixed axis limits in pfu. If None, defaults to ±3/+4 decades
        centered on threshold_flux.
    release_dfs : list of (DataFrame, observed column) or None
        REleASE SELECTION ROWS ALREADY FILTERED TO THIS CHANNEL AND PERIOD, ONE ENTRY PER
        SELECTION FILE TYPE (SEE release_frames_for_plot). None = NO REleASE POINTS.
    """
    # COMPUTE AXIS LIMITS IF NOT EXPLICITLY PROVIDED
    if axis_min is None or axis_max is None:
        log_thresh = math.log10(threshold_flux)
        axis_min = 10 ** (log_thresh - 3.0)
        axis_max = 10 ** (log_thresh + 4.0)

    # ax.set_aspect('equal') ENFORCES A SQUARE PLOTTING AREA INDEPENDENT
    # OF FIGURE SIZE. tight_layout WITH NO LEGEND KEEPS IT CONSISTENT.
    with plt.rc_context({'font.size': PEAK_FLUX_FONTSIZE}):
        fig, ax = plt.subplots(1, 1, figsize=(config.image.peak_flux_width,
                                              config.image.peak_flux_height))

        # FILTER df TO NON-REleASE MODELS ONLY FOR STANDARD COLUMN PLOTTING
        is_release = df['Model'].str.contains('REleASE', case=False, na=False)
        non_release_df = df[~is_release]

        # SHARED COLOR MAP (SEE build_category_colors); FALL BACK TO ONE BUILT FROM THIS df
        if category_colors is None:
            category_colors = build_category_colors(df)
        has_data = False

        # EVERY PREDICTED VALUE A FORECAST GIVES (ONSET PEAK AND/OR MAX FLUX) IS PLOTTED
        for use_pred_col, use_obs_col in PEAK_FLUX_PAIRS:
            drew = _scatter_below_threshold(ax, non_release_df, use_pred_col, threshold_flux,
                                            category_colors, plotted_categories)
            has_data = has_data or drew
            drew = _scatter_pairs(ax, non_release_df, use_pred_col, use_obs_col,
                                  category_colors, plotted_categories)
            has_data = has_data or drew
        # REleASE: BOTH SELECTION FILE TYPES USE THE ONSET PEAK PREDICTION
        for rel_df, rel_obs_col in (release_dfs or []):
            if not rel_df.empty:
                drew = _scatter_pairs(ax, rel_df, RELEASE_PRED_COL, rel_obs_col,
                                      category_colors, plotted_categories, is_release_src=True)
                has_data = has_data or drew

        if not has_data:
            ax.text(0.5, 0.5, 'No data', transform=ax.transAxes,
                    ha='center', va='center', fontsize=12, color='gray')

        log_thresh = math.log10(threshold_flux)
        base_title = energy_channel_string + ', ' + threshold_flux_string
        color_key = base_title.replace('> ', '>=') + ' Event'

        ax.plot([axis_min, axis_max], [axis_min, axis_max],
                color='black', linestyle='--', zorder=0)
        ax.plot([threshold_flux, threshold_flux], [axis_min, axis_max],
                color=config.color.associations[color_key], linestyle='solid', zorder=0)
        ax.plot([axis_min, axis_max], [threshold_flux, threshold_flux],
                color=config.color.associations[color_key], linestyle='solid', zorder=0)

        ax.grid(True, which='major', linestyle='--', linewidth=0.5, alpha=0.7)
        ax.set_title(f'{base_title} — Peak Flux ({period_label})')
        ax.set_xlabel('Observed Peak Flux [pfu]')
        ax.set_ylabel('Predicted Peak Flux [pfu]')
        ax.set_xscale('log')
        ax.set_yscale('log')
        ax.set_xlim([axis_min, axis_max])
        ax.set_ylim([axis_min, axis_max])
        ax.set_aspect('equal', adjustable='box')

        # SHOW A TICK LABEL AT EVERY ORDER OF MAGNITUDE
        import matplotlib.ticker as mticker
        ax.xaxis.set_major_locator(mticker.LogLocator(base=10, numticks=20))
        ax.yaxis.set_major_locator(mticker.LogLocator(base=10, numticks=20))
        ax.xaxis.set_major_formatter(mticker.LogFormatterSciNotation(base=10))
        ax.yaxis.set_major_formatter(mticker.LogFormatterSciNotation(base=10))
        ax.xaxis.set_minor_locator(mticker.LogLocator(base=10, subs='auto', numticks=20))
        ax.yaxis.set_minor_locator(mticker.LogLocator(base=10, subs='auto', numticks=20))
        ax.xaxis.set_minor_formatter(mticker.NullFormatter())
        ax.yaxis.set_minor_formatter(mticker.NullFormatter())

        plt.tight_layout()
        plt.savefig(save, dpi=PEAK_FLUX_DPI, bbox_inches='tight')
        plt.close()

    return True, build_html.build_image(save, write_as_base64=convert_image_to_base64, native_size=True)


def build_peak_flux_legend(df, save, convert_image_to_base64=False,
                           category_colors=None, categories=None):
    """Build a standalone legend image for the peak flux plots.
    WITH categories GIVEN (THE ONES ACTUALLY PLOTTED), ONLY THOSE ARE LISTED;
    OTHERWISE EVERY Model Category IN df. COLORS COME FROM category_colors SO
    THEY MATCH THE PLOTS."""
    if category_colors is None:
        category_colors = build_category_colors(df)
    if categories is None:
        categories = df['Model Category'].dropna().unique()
    categories = sorted(categories)
    if not categories:
        return ''

    handles = [
        matplotlib.patches.Patch(color=_category_color(category_colors, cat), label=cat)
        for cat in categories
    ]

    # USE 2 COLUMNS TO KEEP THE LEGEND COMPACT
    ncol = 2
    nrows = math.ceil(len(handles) / ncol)
    fig_width = 4.0
    fig_height = max(0.5, nrows * 0.28 + 0.3)

    with plt.rc_context({'font.size': PEAK_FLUX_FONTSIZE}):
        fig, ax = plt.subplots(figsize=(fig_width, fig_height))
        ax.axis('off')
        ax.legend(handles=handles, loc='center', framealpha=config.plot.opacity,
                  fontsize='small', ncol=ncol, columnspacing=1.0, handlelength=1.5)
        plt.tight_layout()
        plt.savefig(save, dpi=PEAK_FLUX_DPI, bbox_inches='tight')
        plt.close()

    return build_html.build_image(save, write_as_base64=convert_image_to_base64, native_size=True)

