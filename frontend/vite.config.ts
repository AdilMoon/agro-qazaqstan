import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  plugins:[react()],css:{postcss:{}},
  server:{port:5173,strictPort:true,proxy:{'/api':{target:'http://127.0.0.1:8000',changeOrigin:true}}},
  build:{chunkSizeWarningLimit:1200,rollupOptions:{output:{manualChunks:{map:['maplibre-gl'],charts:['recharts']}}}}
});
