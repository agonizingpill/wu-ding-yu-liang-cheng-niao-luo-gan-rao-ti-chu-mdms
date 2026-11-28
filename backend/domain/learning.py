import numpy as np
from sklearn.decomposition import FastICA
from sklearn.preprocessing import StandardScaler

AXIS_INDEX = {0: 0, 1: 1, 2: 2, '0': 0, '1': 1, '2': 2,
              '载荷': 0, '风振': 1, '底座': 2, 'load': 0, 'wind': 1, 'base': 2}


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and np.isfinite(value)


def _axes(data):
    raw = data.get('axes', [0, 1, 2])
    try:
        axes = [AXIS_INDEX[x] for x in raw]
    except (KeyError, TypeError):
        raise ValueError('路序须为 0／1／2（载荷／风振／底座）')
    if len(set(axes)) != len(axes):
        raise ValueError('路序不能重复')
    return axes


def _row(probes, axes):
    if not isinstance(probes, list) or len(probes) != 3:
        raise ValueError('须录入三路有限读数')
    values = [probes[i] for i in axes]
    if not all(_finite(x) for x in values):
        raise ValueError('所选路序读数不齐')
    return values


def calculate(data):
    axes = _axes(data)
    matrix = [_row(r['probes'], axes) for r in data['baseline']]
    if len(matrix) < 20:
        raise ValueError('同秤历史对应路序的可用窗不足')
    train, test = matrix[:-12], matrix[-12:]
    if len(train) < 8:
        raise ValueError('同秤历史对应路序的可用窗不足')
    scale = StandardScaler().fit(train)
    model = FastICA(n_components=len(axes), whiten='unit-variance', random_state=24,
                    max_iter=1400, tol=.001)
    model.fit(scale.transform(train))
    detection = np.max(np.abs(model.transform(scale.transform(test))), axis=1)
    query = model.transform(scale.transform([_row(data['target']['probes'], axes)]))[0]
    return {'score': round(float(max(abs(query))), 4),
            'cutoff': round(float(np.quantile(detection, .95)), 4),
            'components': query.round(4).tolist(), 'baseline': len(matrix),
            'held_out': len(test), 'axes': axes, 'n_components': len(axes)}
