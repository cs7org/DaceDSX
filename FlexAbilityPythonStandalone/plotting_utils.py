"""Discrete scheduling-interval plotting helpers (no model changes)."""
import json
from pathlib import Path
import matplotlib.pyplot as plt


def time_step_hours(config_name):
    with (Path(__file__).resolve().parent / config_name).open(encoding='utf-8') as f:
        return float(json.load(f)['simulation']['time_step_h'])


def time_edges(starts, dt):
    starts = list(starts)
    if not starts:
        raise ValueError('No simulation steps to plot')
    return starts + [starts[-1] + dt]


def interval_step(starts, values, dt, **kwargs):
    """Display one interval-start value across its entire scheduling interval."""
    starts, values = list(starts), list(values)
    if len(starts) != len(values):
        raise ValueError('Expected one value for each interval start')
    if kwargs.get('marker'):
        kwargs.setdefault('markevery', list(range(len(values))))
    return plt.step(time_edges(starts, dt), values + [values[-1]], where='post', **kwargs)


def interval_fill(starts, lower, upper, dt, **kwargs):
    lower, upper = list(lower), list(upper)
    return plt.fill_between(time_edges(starts, dt), lower + [lower[-1]], upper + [upper[-1]], step='post', **kwargs)


def format_time_axis(starts, dt):
    edges = time_edges(starts, dt)
    plt.xlim(edges[0], edges[-1])
    plt.xticks(edges)
    plt.xlabel('Simulation time [h]')
