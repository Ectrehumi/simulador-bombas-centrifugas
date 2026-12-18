import csv
from pathlib import Path
import shutil
import tempfile
import unittest
import numpy as np
from catalogo import BASE, CatalogError, load_catalog
from motor import make_curve, find_stable_operating_point, system_carranza, system_darcy_series, efficiency_at

# Valores del motor original antes de migrar el catálogo. Q en m³/h, H en m.
REFERENCE = {
    "ZHOU_2013": [(35.1016942737,29.8622082585),(35.1417766204,29.8662511800),(35.2035244727,29.8724877610)],
    "ANTON_2022": [(102.5058583004,42.6453221066),(103.2525812689,42.8536884614),(103.5121431135,42.9264585459)],
    "XUE_2022": [(2.9380489205,28.0195330159),(2.8916095956,28.0189888100),(2.8915970563,28.0189886640)],
    "CARRANZA_P1": [(4.9095301697,93.5367654860),(4.8672438008,92.2850851319),(4.8698575788,92.3621392517)],
    "CARRANZA_P2": [(6.0222172718,80.7906231789),(5.9966507830,80.1585245539),(5.9982173505,80.1971783826)],
    "CARRANZA_P3": [(4.7441013689,85.5971793317),(4.6854519745,83.6223453567),(4.6870629618,83.6762621149)],
}


def append(folder, filename, row):
    path = folder / filename
    with path.open(encoding='utf-8-sig',newline='') as f:
        fields = csv.DictReader(f).fieldnames
    with path.open('a',encoding='utf-8',newline='') as f:
        csv.DictWriter(f,fieldnames=fields).writerow(row)


def add_demo(folder):
    """Datos sintéticos EXCLUSIVOS de prueba, jamás incluidos en el CSV entregado."""
    append(folder,'bombas.csv',dict(bomba_id='TEST_NUEVA',nombre='Bomba sintética de prueba'))
    for i,rpm in enumerate([1500,1800],1):
        cid=f'TEST_CURVA_{i}'
        append(folder,'curvas.csv',dict(curva_id=cid,bomba_id='TEST_NUEVA',tipo_curva='QH',rpm=rpm,
            fluido_id='AGUA_20C',sistema_id_preferido='DARCY_REFERENCIA',fuente='Solo prueba'))
        for point,(q,h) in enumerate([(0,40),(10,35),(30,20)],1):
            append(folder,'puntos_curva.csv',dict(curva_id=cid,bomba_id='TEST_NUEVA',punto=point,caudal_m3_h=q,altura_m=h))


class Tests(unittest.TestCase):
    def test_18_reference_values(self):
        cat=load_catalog()
        self.assertEqual(len(cat['curves']),6)
        self.assertEqual(sum(len(c['Q']) for c in cat['curves'].values()),69)
        for c in cat['curves'].values():
            s=cat['systems'][c['system_id']]
            f=cat['fluids'][s['fluid_id']]
            if s['model']=='carranza':
                hs=lambda q:system_carranza(q,f['rho'],f['SG'],s['A'],s['B'],s['branches'])
            else:
                hs=lambda q:system_darcy_series(q,f['rho'],f['mu'],s['dz'],s['p1'],s['p2'],s['segments'])
            for method, expected in zip(['Cuadrático','Lineal','PCHIP'],REFERENCE[c['bomba_id']]):
                with self.subTest(pump=c['bomba_id'],method=method):
                    hb,_=make_curve(c['Q'],c['H'],method)
                    q,_,stable=find_stable_operating_point(c['Q'],hb,hs)
                    self.assertEqual(stable,1)
                    np.testing.assert_allclose([q,float(hb(q))],expected,rtol=0,atol=1e-8)
                    self.assertLess(abs(hb(q)-hs(q)),1e-6)

    def test_new_bomb_and_two_curves_without_code_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'Base_Datos_CSV'
            shutil.copytree(BASE,folder)
            before=load_catalog(folder)
            add_demo(folder)
            cat=load_catalog(folder)
            self.assertEqual(len(cat['pumps']),7)
            self.assertEqual(len(cat['curves']),8)
            self.assertNotEqual(before['revision'],cat['revision'])
            for cid in ['TEST_CURVA_1','TEST_CURVA_2']:
                c=cat['curves'][cid]
                self.assertEqual(c['bomba_id'],'TEST_NUEVA')
                self.assertTrue(np.isnan(c['eta']).all())
                hb,_=make_curve(c['Q'],c['H'],'PCHIP')
                s=cat['systems'][c['system_id']]; f=cat['fluids'][s['fluid_id']]
                q,_,stable=find_stable_operating_point(c['Q'],hb,lambda q:system_darcy_series(q,f['rho'],f['mu'],s['dz'],s['p1'],s['p2'],s['segments']))
                self.assertEqual(stable,1)
                self.assertTrue(np.isnan(efficiency_at(q,np.array(c['Q']),np.array(c['eta']))))

    def test_invalid_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'Base_Datos_CSV'
            shutil.copytree(BASE,folder)
            append(folder,'puntos_curva.csv',dict(curva_id='NO_EXISTE',bomba_id='ZHOU_2013',punto=1,caudal_m3_h=1,altura_m=20))
            with self.assertRaisesRegex(CatalogError,'curva_id'):
                load_catalog(folder)

    def test_duplicate_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'Base_Datos_CSV'
            shutil.copytree(BASE,folder)
            append(folder,'puntos_curva.csv',dict(curva_id='ZHOU_2013_QH_2850',bomba_id='ZHOU_2013',punto=14,caudal_m3_h=0,altura_m=20))
            with self.assertRaisesRegex(CatalogError,'caudales repetidos'):
                load_catalog(folder)

    def test_efficiency_missing_not_inferred(self):
        self.assertTrue(np.isnan(efficiency_at(5,np.array([0,10,20]),np.array([0,np.nan,50]))))
        self.assertEqual(efficiency_at(5,np.array([0,10,20]),np.array([0,20,50])),10)

if __name__=='__main__':
    unittest.main(verbosity=2)
