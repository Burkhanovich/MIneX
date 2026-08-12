"use client";

import { useEffect, useState } from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer
} from "recharts";
import { Activity, Truck, AlertTriangle, CheckCircle, Map as MapIcon } from "lucide-react";
import Link from "next/link";

interface KPI {
  as_of: string;
  today_volume_m3: number;
  today_trips: number;
  active_vehicles: number;
  shift: string;
  discrepancy_pct: number;
  discrepancy_status: "ok" | "check";
  simulation_mode: boolean;
}

export default function Dashboard() {
  const [kpi, setKpi] = useState<KPI | null>(null);
  const [chartData, setChartData] = useState<any[]>([]);

  useEffect(() => {
    // Polling simulation data from backend
    const fetchData = async () => {
      try {
        const res = await fetch("http://localhost:8000/api/v1/dashboard/kpi");
        if (res.ok) {
          const data = await res.json();
          setKpi(data);
        }

        const chartRes = await fetch("http://localhost:8000/api/v1/dashboard/chart/weekly-volume");
        if (chartRes.ok) {
          const cData = await chartRes.json();
          setChartData(cData.data);
        }
      } catch (err) {
        console.error("Error fetching data:", err);
      }
    };

    fetchData();
    // Chart data fetched only once — no polling to prevent re-animation
    const interval = setInterval(() => {
      fetch("http://localhost:8000/api/v1/dashboard/kpi")
        .then(r => r.ok ? r.json() : null)
        .then(data => { if (data) setKpi(data); })
        .catch(() => {});
    }, 10000);
    return () => clearInterval(interval);
  }, []);

  if (!kpi) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-slate-900 text-white">
        <div className="animate-spin rounded-full h-12 w-12 border-t-2 border-b-2 border-blue-500"></div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-200 p-8">
      <header className="mb-8 flex justify-between items-end border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-3xl font-bold bg-clip-text text-transparent bg-gradient-to-r from-blue-400 to-emerald-400">
            MineOS · ERP
          </h1>
          <p className="text-sm text-slate-400 mt-1">Hajm nazorati va logistika boshqaruvi</p>
        </div>
        <div className="text-right flex flex-col items-end">
          <div className="flex gap-3 mb-2">
            <Link href="/map3d" className="flex items-center gap-2 px-4 py-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-sm font-medium transition-colors shadow-lg shadow-blue-900/20">
              <MapIcon className="w-4 h-4" />
              3D Karta
            </Link>
            {kpi.simulation_mode && (
              <span className="inline-block px-3 py-1.5 bg-yellow-500/20 text-yellow-400 rounded-lg text-sm font-medium border border-yellow-500/30">
                SIMULYATSIYA REJIMI
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500">Smena: <span className="font-bold text-slate-300">{kpi.shift}</span> | {new Date(kpi.as_of).toLocaleTimeString()}</p>
        </div>
      </header>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
        {/* Card 1 */}
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-lg shadow-black/20">
          <div className="flex justify-between items-start mb-4">
            <div>
              <p className="text-sm font-medium text-slate-400">Kunlik hajm (AI)</p>
              <h3 className="text-3xl font-bold text-white mt-1">{kpi.today_volume_m3.toLocaleString()} <span className="text-lg text-slate-500">m³</span></h3>
            </div>
            <div className="p-3 bg-blue-500/10 rounded-lg">
              <Activity className="w-6 h-6 text-blue-400" />
            </div>
          </div>
        </div>

        {/* Card 2 */}
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-lg shadow-black/20">
          <div className="flex justify-between items-start mb-4">
            <div>
              <p className="text-sm font-medium text-slate-400">Qatnovlar (GPS)</p>
              <h3 className="text-3xl font-bold text-white mt-1">{kpi.today_trips} <span className="text-lg text-slate-500">marta</span></h3>
            </div>
            <div className="p-3 bg-indigo-500/10 rounded-lg">
              <Truck className="w-6 h-6 text-indigo-400" />
            </div>
          </div>
        </div>

        {/* Card 3 */}
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-lg shadow-black/20">
          <div className="flex justify-between items-start mb-4">
            <div>
              <p className="text-sm font-medium text-slate-400">Faol mashinalar</p>
              <h3 className="text-3xl font-bold text-white mt-1">{kpi.active_vehicles} <span className="text-lg text-slate-500">ta</span></h3>
            </div>
            <div className="p-3 bg-emerald-500/10 rounded-lg">
              <CheckCircle className="w-6 h-6 text-emerald-400" />
            </div>
          </div>
        </div>

        {/* Card 4 - Control Loop */}
        <div className={`bg-slate-900 border rounded-xl p-6 shadow-lg shadow-black/20 ${kpi.discrepancy_status === 'check' ? 'border-red-500/50' : 'border-emerald-500/50'}`}>
          <div className="flex justify-between items-start mb-4">
            <div>
              <p className="text-sm font-medium text-slate-400">Nazorat halqasi farqi</p>
              <h3 className={`text-3xl font-bold mt-1 ${kpi.discrepancy_status === 'check' ? 'text-red-400' : 'text-emerald-400'}`}>
                {kpi.discrepancy_pct}%
              </h3>
            </div>
            <div className={`p-3 rounded-lg ${kpi.discrepancy_status === 'check' ? 'bg-red-500/10' : 'bg-emerald-500/10'}`}>
              {kpi.discrepancy_status === 'check' ? <AlertTriangle className="w-6 h-6 text-red-400" /> : <CheckCircle className="w-6 h-6 text-emerald-400" />}
            </div>
          </div>
          <p className="text-xs text-slate-400">AI va Tarozi solishtirmasi</p>
        </div>
      </div>

      {/* Chart Section */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-lg shadow-black/20">
        <h2 className="text-lg font-semibold text-white mb-6">7 kunlik AI va Tarozi hajmi dinamikasi</h2>
        <div className="h-[400px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 5, right: 30, left: 20, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
              <XAxis dataKey="date" stroke="#64748b" tick={{ fill: '#64748b' }} axisLine={false} tickLine={false} />
              <YAxis stroke="#64748b" tick={{ fill: '#64748b' }} axisLine={false} tickLine={false} />
              <Tooltip 
                contentStyle={{ backgroundColor: '#0f172a', borderColor: '#1e293b', borderRadius: '8px' }}
                itemStyle={{ color: '#e2e8f0' }}
              />
              <Legend wrapperStyle={{ paddingTop: '20px' }} />
              <Line type="monotone" name="AI Hajmi (m³)" dataKey="ai_volume_m3" stroke="#3b82f6" strokeWidth={3} dot={{ r: 4, fill: '#3b82f6' }} activeDot={{ r: 6 }} isAnimationActive={false} />
              <Line type="monotone" name="Tarozi (m³)" dataKey="scale_volume_m3" stroke="#10b981" strokeWidth={3} dot={{ r: 4, fill: '#10b981' }} activeDot={{ r: 6 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
