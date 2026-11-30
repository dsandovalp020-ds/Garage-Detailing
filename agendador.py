#!/usr/bin/env python3
"""Asistente local para agendar citas de Garage Detailing."""

import argparse
from contextlib import closing
from datetime import datetime
import os
import re
import sqlite3
import sys


def abrir_agenda(ruta):
    descriptor = os.open(ruta, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(descriptor)
    conexion = sqlite3.connect(ruta)
    conexion.execute(
        """CREATE TABLE IF NOT EXISTS citas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            contacto TEXT NOT NULL,
            servicio TEXT NOT NULL,
            fecha_hora TEXT NOT NULL UNIQUE
        )"""
    )
    return conexion


def agendar(conexion, nombre, contacto, servicio, fecha, hora, ahora=None):
    nombre, contacto, servicio = (valor.strip() for valor in (nombre, contacto, servicio))
    if not all((nombre, contacto, servicio)):
        raise ValueError("El nombre, contacto y servicio son obligatorios.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha) or not re.fullmatch(
        r"\d{2}:00", hora
    ):
        raise ValueError("Use fecha AAAA-MM-DD y hora HH:00 (formato de 24 horas).")
    try:
        fecha_hora = datetime.strptime(f"{fecha} {hora}", "%Y-%m-%d %H:%M")
    except ValueError as error:
        raise ValueError("La fecha o la hora no es válida.") from error
    if fecha_hora <= (ahora or datetime.now()):
        raise ValueError("La cita debe ser en el futuro.")
    try:
        with conexion:
            cursor = conexion.execute(
                "INSERT INTO citas (nombre, contacto, servicio, fecha_hora) VALUES (?, ?, ?, ?)",
                (nombre, contacto, servicio, fecha_hora.isoformat(timespec="minutes")),
            )
        return cursor.lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError("Ese horario ya está reservado.") from error


def listar(conexion):
    return conexion.execute(
        "SELECT id, nombre, contacto, servicio, fecha_hora FROM citas ORDER BY fecha_hora"
    ).fetchall()


def cancelar(conexion, identificador):
    with conexion:
        cursor = conexion.execute("DELETE FROM citas WHERE id = ?", (identificador,))
    return cursor.rowcount > 0


def iniciar(conexion):
    print("Bienvenido al asistente de citas de Garage Detailing.")
    while True:
        print("\n1. Agendar cita\n2. Ver citas\n3. Cancelar cita\n4. Salir")
        opcion = input("Seleccione una opción: ").strip()
        if opcion == "1":
            nombre = input("Nombre: ")
            contacto = input("Teléfono o contacto: ")
            servicio = input("Servicio solicitado: ")
            fecha = input("Fecha (AAAA-MM-DD): ").strip()
            hora = input("Hora (HH:00, formato de 24 horas): ").strip()
            try:
                identificador = agendar(conexion, nombre, contacto, servicio, fecha, hora)
                print(f"Cita agendada. Número de cita: {identificador}")
            except ValueError as error:
                print(f"No se pudo agendar: {error}")
        elif opcion == "2":
            citas = listar(conexion)
            if not citas:
                print("No hay citas registradas.")
            for identificador, nombre, contacto, servicio, fecha_hora in citas:
                print(f"{identificador} | {fecha_hora.replace('T', ' ')} | {nombre} | {contacto} | {servicio}")
        elif opcion == "3":
            identificador = input("Número de cita a cancelar: ").strip()
            if (
                not identificador.isascii()
                or not identificador.isdigit()
                or len(identificador) > 18
            ):
                print("Ingrese un número de cita válido.")
            elif cancelar(conexion, int(identificador)):
                print("Cita cancelada.")
            else:
                print("No se encontró esa cita.")
        elif opcion == "4":
            print("Hasta luego.")
            return
        else:
            print("Seleccione una opción válida.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="citas.db", help="Ruta de la agenda SQLite")
    args = parser.parse_args()
    try:
        with closing(abrir_agenda(args.db)) as conexion:
            iniciar(conexion)
    except (EOFError, KeyboardInterrupt):
        print("\nHasta luego.")
    except (OSError, sqlite3.Error) as error:
        print(f"No se pudo utilizar la agenda: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
