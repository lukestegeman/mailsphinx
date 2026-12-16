from ..utils import build_html
from ..utils import build_legend
from ..utils import config
from ..utils import filter_objects
from ..utils import manipulate_keys
from ..utils import plot_advanced_warning
from ..utils import plot_contingency
from ..utils import plot_peak_flux
from ..utils import plot_probability
from ..utils import tabulate_contingency_metrics

import numpy as np
import os


def _norm_energy_key(key):
    """Strip REleASE mismatch suffix for channel comparison."""
    return key.split('_min.')[0]


def _is_configured_channel(energy_key, threshold_key):
    """Return True if this (energy, threshold) pair is in the configured list."""
    norm = _norm_energy_key(energy_key)
    return any(norm == ek and threshold_key == tk
               for ek, tk, _ in config.order.energy_channel_threshold_order)


def _configured_thresholds_for_energy_key(energy_key):
    """Return every threshold_key configured for this (normalized) energy
    channel, per config.order.energy_channel_threshold_order."""
    norm = _norm_energy_key(energy_key)
    return [tk for ek, tk, _ in config.order.energy_channel_threshold_order if ek == norm]


def _section_heading_label(energy_key):
    """Build the section heading label for an energy channel, including
    the threshold when there's exactly one configured threshold for it
    (the common case), so headings read "> 10 MeV, > 10 pfu" instead of
    just "> 10 MeV" -- consistent with how every other section (Overview,
    Contingency Tables, Metrics Summary) labels channels. If more than
    one threshold is configured for the same energy channel, falls back
    to the energy-only label, since a single threshold can no longer
    unambiguously represent the whole heading."""
    energy_channel_string = manipulate_keys.convert_energy_key_to_string(energy_key)
    thresholds = _configured_thresholds_for_energy_key(energy_key)
    if len(thresholds) == 1:
        threshold_string = manipulate_keys.convert_threshold_key_to_string(thresholds[0])
        return f'{energy_channel_string}, {threshold_string}'
    return energy_channel_string


def build_model_section(df, weekly_df, week_start, week_end, events, convert_images_to_base64=False):
    # DROP EXCLUDED MODELS (filter_objects.EMAIL_EXCLUDED_MODEL_CATEGORIES) FROM EVERY PLOT IN
    # THIS SECTION. events IS LEFT ALONE: IT ONLY SUPPLIES OBSERVED EVENT TIMES.
    df = filter_objects.drop_email_excluded_models(df)
    weekly_df = filter_objects.drop_email_excluded_models(weekly_df)

    text = build_html.build_section_title('Model Performance Time Series')
    # LEGEND FOR THE CONTINGENCY MARKERS AND EVENT SHADING USED IN THE TIMELINES BELOW
    text += build_html.build_image(build_legend.build_legend_model_performance_image(),
                                   write_as_base64=convert_images_to_base64)

    # MAKE CONTINGENCY TIMELINES
    text += build_html.build_paragraph_title('SEP All Clear Contingency Timelines')
    counter = 0
    for energy_key, energy_group in weekly_df.groupby('Energy Channel Key', observed=False):
        # SKIP THIS ENERGY CHANNEL ENTIRELY IF NONE OF ITS THRESHOLD KEYS
        # ARE IN THE CONFIGURED LIST — AVOIDS RENDERING AN EMPTY HEADING.
        if not any(_is_configured_channel(energy_key, tk)
                   for tk in energy_group['Threshold Key'].unique()):
            continue
        energy_channel_string = _section_heading_label(energy_key)
        if energy_group['Energy Channel Key'].eq(energy_key).any():
            text += build_html.build_paragraph_title(energy_channel_string, sublevel=1)
            for model_category, group in energy_group.groupby('Model Category'):
                for model_flavor, subgroup in group.groupby('Model Flavor'):
                    for threshold_key, subsubgroup in subgroup.groupby('Threshold Key'):
                        if not _is_configured_channel(energy_key, threshold_key):
                            continue
                        filtered_events = events[(events['Energy Channel Key'] == energy_key) & (events['Threshold Key'] == threshold_key)]
                        threshold_string = manipulate_keys.convert_threshold_key_to_string(threshold_key)
                        if model_flavor == '':
                            space = ''
                        else:
                            space = ' '
                        title = model_category + space + model_flavor.replace('_', ' ') + ', ' + manipulate_keys.convert_energy_key_to_string(energy_key) + ', ' + threshold_string
                        text += plot_contingency.build_contingency_plot(title, subsubgroup, os.path.join(config.path.email_image, 'contingency-' + str(counter) + '.jpg'), week_start, week_end, filtered_events, convert_image_to_base64=convert_images_to_base64)
                        counter += 1

    # MAKE ADVANCED WARNING TIMELINES
    if len(events) > 0:
        counter = 0
        text += build_html.build_paragraph_title('Advanced Warning Time Comparison')
        for energy_key, energy_group in weekly_df.groupby('Energy Channel Key', observed=False):
            if not any(_is_configured_channel(energy_key, tk)
                       for tk in energy_group['Threshold Key'].unique()):
                continue
            energy_channel_string = _section_heading_label(energy_key)
            if energy_group['Energy Channel Key'].eq(energy_key).any():
                energy_reached = True
                for threshold_key, group in energy_group.groupby('Threshold Key'):
                    if not _is_configured_channel(energy_key, threshold_key):
                        continue
                    # DUM MODELS (Baseline CME/Flare/Protons, Median Peak DUM)
                    # ARE EXCLUDED FROM ADVANCED WARNING TIME -- THIS METRIC IS
                    # MEANINGLESS FOR THEM, SINCE THEY ARE CONSTRUCTED AFTER THE
                    # FACT FROM AN OBSERVED EVENT'S OWN TRIGGER/TIMING, NOT
                    # ISSUED IN ADVANCE OF IT THE WAY A REAL FORECAST IS.
                    group = group[group['Evaluation Status'] != 'DUM Model Inserted']
                    if group.empty:
                        continue
                    filtered_events = events[(events['Energy Channel Key'] == energy_key) & (events['Threshold Key'] == threshold_key)]
                    for event_key, event_group in filtered_events.groupby('Observed SEP Threshold Crossing Time'):
                        if energy_reached:
                            text += build_html.build_paragraph_title(energy_channel_string, sublevel=1)
                            energy_reached = False
                        title = 'Event starting on ' + event_key.strftime('%Y-%m-%d %H:%M:%S')
                        text += plot_advanced_warning.build_advanced_warning_plot(title, group, os.path.join(config.path.email_image, 'advanced-warning-' + str(counter) + '.jpg'), week_start, week_end, event_group, convert_image_to_base64=convert_images_to_base64)
                        counter += 1

    # MAKE PROBABILITY TIMELINES WITH VERTICAL HISTOGRAMS
    text += build_html.build_paragraph_title('SEP Probability Timelines')
    counter = 0
    for energy_key, energy_group in weekly_df.groupby('Energy Channel Key', observed=False):
        if not any(_is_configured_channel(energy_key, tk)
                   for tk in energy_group['Threshold Key'].unique()):
            continue
        energy_channel_string = _section_heading_label(energy_key)
        if not filter_objects.is_column_empty(energy_group, 'Predicted SEP Probability'):
            text += build_html.build_paragraph_title(energy_channel_string, sublevel=1)
            for name, group in energy_group.groupby('Model Category'):
                if not filter_objects.is_column_empty(group, 'Predicted SEP Probability'):
                    filtered_events = events[(events['Energy Channel Key'] == energy_key)]
                    unique_model_flavors = group['Model Flavor'].unique()
                    unique_model_flavors_with_probability = []
                    for model_flavor in unique_model_flavors:
                        if not filter_objects.is_column_empty(group[group['Model Flavor'] == model_flavor], 'Predicted SEP Probability'):
                            unique_model_flavors_with_probability.append(model_flavor)
                    need_legend = len(unique_model_flavors_with_probability) > 1
                    if not need_legend:
                        subname = ' ' + unique_model_flavors[0]
                    else:
                        subname = ''
                    text += plot_probability.build_probability_plot(name + subname + ', ' + manipulate_keys.convert_energy_key_to_string(energy_key), group, os.path.join(config.path.email_image, 'probability-histogram-' + str(counter) + '.jpg'), week_start, week_end, filtered_events, need_legend=need_legend, convert_image_to_base64=convert_images_to_base64)
                    counter += 1

    # MAKE PREDICTED PEAK FLUX VS. OBSERVED PEAK FLUX — 2 PLOTS PER CHANNEL: ALL TIME AND
    # THIS PERIOD, EACH SHOWING ONSET PEAK AND MAX FLUX PAIRS TOGETHER (plot_peak_flux.PEAK_FLUX_PAIRS).
    # ITERATE OVER CONFIGURED CHANNELS FROM df (NOT weekly_df) SO THAT MODELS
    # WITH NO FORECASTS IN THE CURRENT PERIOD STILL APPEAR IN ALL-TIME PLOTS.
    counter = 0
    section_started = False
    # ONE COLOR PER MODEL CATEGORY, SHARED BY EVERY PEAK FLUX PLOT AND LEGEND
    category_colors = plot_peak_flux.build_category_colors(df)
    # REleASE SELECTIONS, READ ONCE PER FILE TYPE, FILTERED PER CHANNEL AND PERIOD BELOW
    release_all = {d[3]: plot_peak_flux.load_release_selections(d[3])
                   for d in (plot_peak_flux.ONSET_PEAK, plot_peak_flux.MAX_FLUX)}
    for energy_key, threshold_key, (axis_min, axis_max) in config.order.energy_channel_threshold_order:
        energy_channel_string = manipulate_keys.convert_energy_key_to_string(energy_key)
        threshold_flux_string = manipulate_keys.convert_threshold_key_to_string(threshold_key)
        threshold_flux = float(threshold_flux_string.lstrip('> ').rstrip(' pfu'))

        # NORMALIZE ENERGY KEY SO REleASE MISMATCH ROWS ARE INCLUDED
        all_time_mask = (
            df['Energy Channel Key'].apply(_norm_energy_key).eq(energy_key) &
            (df['Threshold Key'] == threshold_key)
        )
        period_mask = (
            weekly_df['Energy Channel Key'].apply(_norm_energy_key).eq(energy_key) &
            (weekly_df['Threshold Key'] == threshold_key)
        )
        all_time_subgroup = df[all_time_mask]
        period_subgroup = weekly_df[period_mask]

        channel_plots = []
        # CATEGORIES WITH AT LEAST ONE POINT IN THIS CHANNEL'S 2 PLOTS (FILLED BY THE PLOTS)
        plotted_categories = set()
        # ALL TIME = EVERYTHING BEFORE THE END OF THIS EMAIL'S PERIOD; THIS PERIOD = INSIDE IT
        for source_df, period_label, rel_start in [
            (all_time_subgroup, 'All Time',    None),
            (period_subgroup,   'This Period', week_start),
        ]:
            release_dfs = plot_peak_flux.release_frames_for_plot(
                release_all, energy_key, threshold_key, start=rel_start, end=week_end)
            plot_path = os.path.join(
                config.path.email_image,
                f'predicted-peak-flux-vs-observed-peak-flux-{counter}.jpg')
            counter += 1
            plot_exists, plot_text = plot_peak_flux.plot_peak_flux_single(
                energy_channel_string, threshold_flux_string,
                source_df, plot_path, threshold_flux, period_label,
                axis_min=axis_min, axis_max=axis_max,
                convert_image_to_base64=convert_images_to_base64,
                category_colors=category_colors,
                plotted_categories=plotted_categories,
                release_dfs=release_dfs)
            if plot_exists:
                channel_plots.append(plot_text)

        if not section_started:
            section_started = True
            text += build_html.build_paragraph_title(
                'Predicted Peak Flux vs. Observed Peak Flux')
            text += build_html.build_regular_text(
                'MailSPHINX peak flux plots are for diagnostic purposes and may not match '
                'plots produced by SPHINX, where strict selections have been applied for '
                'validation purposes.')
        text += build_html.build_paragraph_title(
            f'{energy_channel_string}, {threshold_flux_string}', sublevel=1)
        # SINGLE SHARED LEGEND FOR BOTH PLOTS IN THIS CHANNEL, SHOWN ABOVE THEM. BUILT AFTER
        # THE PLOTS (IT NEEDS plotted_categories) BUT INSERTED INTO THE HTML BEFORE THEM.
        legend_path = os.path.join(
            config.path.email_image,
            f'peak-flux-legend-{counter}.jpg')
        counter += 1
        text += plot_peak_flux.build_peak_flux_legend(
            df, legend_path,
            convert_image_to_base64=convert_images_to_base64,
            category_colors=category_colors,
            categories=plotted_categories)
        for plot_text in channel_plots:
            text += plot_text
    text += build_html.build_divider()
    return text

