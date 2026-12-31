"""
Detector de dominio SST.
Identifica si una pregunta está relacionada con Seguridad y Salud en el Trabajo.
"""
import logging
import re
from enum import Enum

logger = logging.getLogger(__name__)


class DomainType(Enum):
    """Tipos de dominio detectados."""
    SST = "sst"
    OTHER = "other"


class SSTDomainDetector:
    """Detecta si una pregunta está relacionada con SST."""

    # Palabras clave relacionadas con SST
    SST_KEYWORDS = [
        # Seguridad general
        "seguridad", "peligro", "riesgo", "accidente", "lesión", "lesiones",
        "herida", "injury", "hazard", "safety", "dangerous", "peligroso",

        # Salud ocupacional
        "salud", "enfermedad", "enfermedad ocupacional", "salud ocupacional",
        "health", "occupational", "disease", "illness", "enfermedad profesional",

        # Trabajo
        "trabajo", "laboral", "empleado", "trabajador", "employee", "worker",
        "workplace", "sitio de trabajo", "puesto",

        # Equipos y EPP
        "ppe", "epp", "equipo de protección", "protección personal", "protective",
        "casco", "chaleco", "guantes", "respirador", "arnés", "boots",

        # Normativas SST
        "norma", "decreto", "resolución", "ley", "reglamento", "regulation",
        "compliance", "normativa", "1072", "1562", "1401",

        # Procedimientos
        "procedimiento", "protocolo", "evaluación", "assessment", "auditoría",
        "capacitación", "training", "emergencia", "evacuación", "reporte",
        "incident", "aro",

        # Comités y responsables
        "comité", "copasst", "sst", "sgsst", "sg-sst", "arl",
        "responsable", "delegado", "coordinador", "supervisor",

        # Factores de riesgo
        "ruido", "químico", "ergonómico", "biológico", "psicosocial",
        "estrés", "fatiga", "quemadura", "intoxicación", "virus",
        "bacteria", "exposición", "contaminación",

        # Documentos
        "ausentismo", "reporte de accidente", "matriz de riesgos",
        "plan de emergencia", "brigada", "primeros auxilios",
    ]

    # Temas claramente ajenos a SST. Si aparecen y no hay una referencia
    # explícita a un documento, la consulta se rechaza.
    OFF_TOPIC_KEYWORDS = [
        "arquitectura", "hexagonal", "programación", "programacion", "código",
        "codigo", "software", "hardware", "framework", "microservicio",
        "microservicios", "backend", "frontend", "api", "rest", "graphql",
        "base de datos", "bd", "sql", "postgres", "postgresql", "oracle",
        "mysql", "docker", "kubernetes", "podman", "python", "java",
        "javascript", "typescript", "react", "next.js", "spring", "hibernate",
        "rag", "llm", "embedding", "embeddings", "vector", "modelo de lenguaje",
        "inteligencia artificial", "machine learning", "deep learning",
        "algoritmo", "compilador", "servidor", "redes", "ciberseguridad",
        "hacking", "pentest", "devops", "git", "github", "scrum", "jira",
    ]

    # Patrones de conversación meta sobre el asistente (no sobre SST)
    META_PATTERNS = [
        r"\bqu[eé] modelo (eres|usas|utilizas)\b",
        r"\beres (un |una )?(bot|modelo|humano|ia|inteligencia artificial)\b",
        r"\bqui[eé]n (eres|te cre[oó]|te program[oó])\b",
        r"\bc[oó]mo (funcionas|est[aá]s|te llamas)\b",
        r"\bcu[aá]l es tu (nombre|prop[oó]sito|contexto|base)\b",
        r"\bqu[eé] eres\b",
        r"\bqu[eé] puedes hacer\b",
        r"\btu (base de datos|contexto|modelo|entrenamiento)\b",
        r"\btiene que ver con\b",
        r"\bno tiene nada que ver\b",
        r"\bhablar de\b",
        r"\bsabes de\b",
        r"\bme puedes (decir|contar) sobre\b",
    ]

    # Patrones que indican que la pregunta continúa el tema anterior
    FOLLOW_UP_PATTERNS = [
        r"^(y|pero|entonces|adem[aá]s|tambi[eé]n|ahora|eso|esos|esas|ese|esa|esto|esta)\b",
        r"^(dame|d[aá]melos|mu[eé]strame|mu[eé]stramelos|expl[ií]came|"
        r"res[uú]melo|res[uú]meme|hazme|haz)\b",
        r"\b(en|una) tabla\b",
        r"\bde (esos|esas|ellos|ellas|lo anterior)\b",
        r"\blo mismo\b",
        r"^(cu[aá]l|cu[aá]les|cu[aá]nto|cu[aá]ntos)\b",
    ]

    # Palabras contextuales que refuerzan SST
    SST_CONTEXT = [
        "empresa", "organización", "fábrica", "oficina", "industria",
        "construcción", "minería", "hospital", "institución",
    ]

    @classmethod
    def _contains(cls, text: str, keyword: str) -> bool:
        """Busca una palabra/frase completa (evita falsos positivos)."""
        return re.search(r"\b" + re.escape(keyword) + r"\b", text) is not None

    @classmethod
    def is_off_topic(cls, question: str) -> bool:
        """
        Determina si la pregunta trata un tema ajeno a SST o pregunta sobre
        el propio asistente (modelo, RAG, arquitectura, código, etc.).

        Args:
            question: Pregunta del usuario

        Returns:
            bool: True si es claramente fuera de dominio
        """
        question_lower = question.lower()

        if any(re.search(pattern, question_lower) for pattern in cls.META_PATTERNS):
            logger.debug("Tema meta detectado (sobre el asistente)")
            return True

        for keyword in cls.OFF_TOPIC_KEYWORDS:
            if cls._contains(question_lower, keyword):
                logger.debug(f"Tema ajeno detectado: '{keyword}'")
                return True

        return False

    @classmethod
    def is_follow_up(cls, question: str) -> bool:
        """
        Determina si la pregunta es una continuación breve de la conversación.

        No implica que sea de SST por sí sola; el llamador debe combinarla con
        el contexto previo de la sesión.

        Args:
            question: Pregunta del usuario

        Returns:
            bool: True si parece un seguimiento
        """
        question_lower = question.lower().strip()
        if len(question_lower.split()) > 25:
            return False

        return any(
            re.search(pattern, question_lower)
            for pattern in cls.FOLLOW_UP_PATTERNS
        )

    @classmethod
    def detect_domain(cls, question: str) -> DomainType:
        """
        Detecta si una pregunta es sobre SST o no.

        Estrategia:
        1. Si es un tema ajeno o meta sobre el asistente → OTHER
        2. Si contiene palabras clave SST explícitas → SST
        3. En cualquier otro caso → OTHER (el seguimiento se evalúa aparte)

        Args:
            question: Pregunta del usuario

        Returns:
            DomainType: SST u OTHER
        """
        question_lower = question.lower()
        logger.debug(f"Detectando dominio para: {question[:50]}...")

        if cls.is_off_topic(question):
            logger.debug("NO-SST: tema ajeno o meta")
            return DomainType.OTHER

        for keyword in cls.SST_KEYWORDS:
            if cls._contains(question_lower, keyword):
                logger.debug(f"SST por palabra clave: '{keyword}'")
                return DomainType.SST

        logger.debug("NO-SST: sin palabras clave SST")
        return DomainType.OTHER

    @classmethod
    def is_sst_related(cls, question: str) -> bool:
        """
        Verifica si es SST.

        Args:
            question: Pregunta del usuario

        Returns:
            bool: True si es SST
        """
        return cls.detect_domain(question) == DomainType.SST
