import React from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import Map3D from '@/components/Map3D';

export default function Map3DPage() {
  return (
    <div className="flex flex-col h-screen bg-slate-950">
      {/* Header */}
      <header className="flex-none p-4 border-b border-slate-800 flex items-center justify-between bg-slate-900/50 backdrop-blur">
        <div className="flex items-center gap-4">
          <Link href="/" className="p-2 rounded-full hover:bg-slate-800 text-slate-400 hover:text-white transition-colors">
            <ArrowLeft className="w-5 h-5" />
          </Link>
          <div>
            <h1 className="text-xl font-bold text-white">3D Kon Xaritasi</h1>
            <p className="text-xs text-slate-400">Muruntov koni (Demo)</p>
          </div>
        </div>
      </header>

      {/* 3D Map Container */}
      <div className="flex-1 relative p-4">
        <Map3D showcaseMode={false} />
      </div>
    </div>
  );
}
