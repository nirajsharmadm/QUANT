import React, { useEffect, useRef } from 'react';
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  type Time,
} from 'lightweight-charts';
import type { IndicatorPoint } from '../types';

interface Props {
  data: IndicatorPoint[];
  overlays: {
    ema9: boolean;
    ema21: boolean;
    ema50: boolean;
    supertrend: boolean;
    bb: boolean;
    vwap: boolean;
  };
  height?: number;
}

export default function CandleChart({ data, overlays, height = 340 }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || data.length === 0) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: '#0b0e13' },
        textColor: '#9aa8bd',
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: '#1a2230' },
        horzLines: { color: '#1a2230' },
      },
      rightPriceScale: { borderColor: '#2c384b' },
      timeScale: { borderColor: '#2c384b', timeVisible: true },
      crosshair: { mode: 0 },
    });

    const candles = chart.addSeries(CandlestickSeries, {
      upColor: '#10b981',
      downColor: '#f43f5e',
      borderVisible: false,
      wickUpColor: '#10b981',
      wickDownColor: '#f43f5e',
    });

    candles.setData(
      data.map((d) => ({
        time: d.date as Time,
        open: d.open,
        high: d.high,
        low: d.low,
        close: d.close,
      }))
    );

    const volSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: '',
    });
    volSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });
    volSeries.setData(
      data.map((d) => ({
        time: d.date as Time,
        value: d.volume,
        color: d.close >= d.open ? 'rgba(16, 185, 129, 0.25)' : 'rgba(244, 63, 94, 0.25)',
      }))
    );

    const addLine = (key: keyof IndicatorPoint, color: string, title: string, lineStyle = 0) => {
      const s = chart.addSeries(LineSeries, {
        color,
        lineWidth: 1,
        title,
        lineStyle,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      s.setData(
        data.map((d) => ({
          time: d.date as Time,
          value: Number(d[key]),
        }))
      );
    };

    if (overlays.ema9) addLine('ema9', '#38bdf8', 'EMA9');
    if (overlays.ema21) addLine('ema21', '#f59e0b', 'EMA21');
    if (overlays.ema50) addLine('ema50', '#c084fc', 'EMA50');
    if (overlays.supertrend) addLine('supertrend', '#10b981', 'ST', 2);
    if (overlays.bb) {
      addLine('bb_upper', '#64748b', 'BB+', 2);
      addLine('bb_lower', '#64748b', 'BB-', 2);
    }
    if (overlays.vwap) addLine('vwap', '#fb7185', 'VWAP');

    chart.timeScale().fitContent();

    const handleResize = () => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
      chart.remove();
    };
  }, [data, overlays, height]);

  return <div ref={containerRef} style={{ width: '100%', height }} />;
}
