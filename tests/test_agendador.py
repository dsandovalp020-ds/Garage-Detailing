import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime

import agendador


class AgendaTests(unittest.TestCase):
    def setUp(self):
        self.directorio = tempfile.TemporaryDirectory()
        self.addCleanup(self.directorio.cleanup)
        self.ruta = os.path.join(self.directorio.name, "citas.db")
        self.conexion = agendador.abrir_agenda(self.ruta)
        self.addCleanup(self.conexion.close)
        self.ahora = datetime(2030, 1, 1, 9)

    def reservar(self, fecha="2030-01-02", hora="10:00"):
        return agendador.agendar(
            self.conexion, " Ana ", " 555 ", " Lavado ", fecha, hora, self.ahora
        )

    def test_persistencia_y_datos(self):
        identificador = self.reservar()
        segunda_conexion = agendador.abrir_agenda(self.ruta)
        self.addCleanup(segunda_conexion.close)
        self.assertEqual(
            agendador.listar(segunda_conexion),
            [(identificador, "Ana", "555", "Lavado", "2030-01-02T10:00")],
        )

    def test_horario_ocupado_y_cancelacion(self):
        identificador = self.reservar()
        with self.assertRaisesRegex(ValueError, "ya está reservado"):
            self.reservar()
        self.assertFalse(agendador.cancelar(self.conexion, identificador + 1))
        self.assertTrue(agendador.cancelar(self.conexion, identificador))
        nuevo = self.reservar()
        self.assertGreater(nuevo, identificador)

    def test_rechaza_datos_invalidos(self):
        for fecha, hora in [
            ("2030-02-30", "10:00"),
            ("2030-01-02", "25:00"),
            ("2030-01-02", "10:30"),
            ("2030-01-01", "09:00"),
            ("2029-12-31", "10:00"),
        ]:
            with self.subTest(fecha=fecha, hora=hora), self.assertRaises(ValueError):
                self.reservar(fecha, hora)
        with self.assertRaisesRegex(ValueError, "obligatorios"):
            agendador.agendar(self.conexion, " ", "555", "Lavado", "2030-01-02", "10:00", self.ahora)
        self.assertEqual(agendador.listar(self.conexion), [])

    def test_menu_y_cierre_de_entrada(self):
        programa = Path(agendador.__file__)
        resultado = subprocess.run(
            [sys.executable, str(programa), "--db", self.ruta],
            input="2\n3\nabc\n",
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("No hay citas registradas.", resultado.stdout)
        self.assertIn("Ingrese un número de cita válido.", resultado.stdout)
        self.assertIn("Hasta luego.", resultado.stdout)


if __name__ == "__main__":
    unittest.main()
