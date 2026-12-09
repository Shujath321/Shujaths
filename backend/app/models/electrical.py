from sqlalchemy import Column, String, Numeric
from geoalchemy2 import Geometry
from app.config import Base


class ElectricDevice(Base):
    __tablename__ = "electric_devices"
    __table_args__ = {"schema": "electrical"}

    device_id = Column(String(50), primary_key=True, index=True)
    device_type = Column(String(50), nullable=False)
    junction_id = Column(String(50), nullable=True)
    nominal_voltage_kv = Column(Numeric(6, 2), nullable=False)
    status = Column(String(20), default="Operating")
    geometry = Column(Geometry("POINT", srid=4326), nullable=True)


class ElectricJunction(Base):
    __tablename__ = "electric_junctions"
    __table_args__ = {"schema": "electrical"}

    junction_id = Column(String(50), primary_key=True, index=True)
    junction_type = Column(String(50), nullable=False)
    voltage_level_kv = Column(Numeric(6, 2), nullable=False)
    structure_junction_id = Column(String(50), nullable=True)
    geometry = Column(Geometry("POINT", srid=4326), nullable=True)


class ElectricLine(Base):
    __tablename__ = "electric_lines"
    __table_args__ = {"schema": "electrical"}

    line_id = Column(String(50), primary_key=True, index=True)
    line_name = Column(String(100), nullable=True)
    from_junction_id = Column(String(50), nullable=False)
    to_junction_id = Column(String(50), nullable=False)
    operating_voltage_kv = Column(Numeric(6, 2), nullable=False)
    conductor_type = Column(String(50), nullable=True)
    length_m = Column(Numeric(10, 2), nullable=True)
    geometry = Column(Geometry("LINESTRING", srid=4326), nullable=True)


class StructureBoundary(Base):
    __tablename__ = "structure_boundary"
    __table_args__ = {"schema": "electrical"}

    structure_boundary_id = Column(String(50), primary_key=True, index=True)
    name = Column(String(100), nullable=True)
    facility_type = Column(String(50), nullable=True)
    geometry = Column(Geometry("POLYGON", srid=4326), nullable=True)


class StructureJunction(Base):
    __tablename__ = "structure_junction"
    __table_args__ = {"schema": "electrical"}

    structure_junction_id = Column(String(50), primary_key=True, index=True)
    structure_type = Column(String(50), nullable=True)
    material = Column(String(50), nullable=True)
    structure_boundary_id = Column(String(50), nullable=True)
    geometry = Column(Geometry("POINT", srid=4326), nullable=True)
