"""
Servicio de procesamiento de queries.
Orquesta la detección de intenciones, búsqueda RAG y generación de respuestas.
"""
import logging
from typing import Dict, Any, Optional

from sst_agent.app.services.llm import generate
from sst_agent.app.services.rag_service import RAGService
from sst_agent.app.services.utils.intention_detector import IntentionDetector, IntentionType
from sst_agent.app.services.utils.response_formatter import ResponseFormatter
from sst_agent.app.services.utils.sst_domain_detector import SSTDomainDetector
from sst_agent.app.services.utils.directory_service import DirectoryService

logger = logging.getLogger(__name__)


class QueryService:
    """Servicio de procesamiento de queries del usuario."""
    
    @staticmethod
    def process_query(question: str, context_summary: Optional[str] = None) -> Dict[str, Any]:
        """
        Procesa una consulta del usuario completa.
        
        Args:
            question: Consulta del usuario
            context_summary: Resumen de conversaciones anteriores (para memoria)
            
        Returns:
            Dict: Respuesta procesada
            
        Raises:
            Exception: Si hay error en el procesamiento
        """
        question = question.strip()
        logger.info(f"Procesando consulta: {question[:50]}...")
        if context_summary:
            logger.debug(f"Usando contexto previo de sesión")
        
        # 1. Detectar intención
        intention = IntentionDetector.detect(question)
        has_greeting = IntentionDetector.has_greeting_prefix(question)
        
        logger.debug(f"Intención detectada: {intention.value}")
        
        # 2. Responder según intención
        if intention == IntentionType.GREETING:
            return ResponseFormatter.format_greeting_response()
        
        if intention == IntentionType.FAREWELL:
            return ResponseFormatter.format_farewell_response()
        
        if intention == IntentionType.THANKS:
            return ResponseFormatter.format_thanks_response()
        
        # 3. Verificar documentos y recuperar contexto ANTES de decidir dominio.
        #    Así una pregunta sobre un documento nuevo (aunque no use palabras
        #    "SST") se considera relevante si el documento coincide.
        has_documents = RAGService.has_documents()
        referenced_filename = None
        if has_documents:
            referenced_filename = RAGService.find_referenced_document(question)

        results = []
        if has_documents:
            try:
                results = RAGService.search_context(
                    question, filename=referenced_filename
                )
            except Exception as e:
                logger.error(f"Error buscando contexto: {e}")

        best_score = max((r.get("score") or 0 for r in results), default=0.0)
        question_lower = question.lower()
        is_off_topic = SSTDomainDetector.is_off_topic(question)
        keyword_sst = SSTDomainDetector.is_sst_related(question)
        references_document = (
            referenced_filename is not None
            or any(
                keyword in question_lower
                for keyword in ("documento", "pdf", "archivo", "anexo", "soporte")
            )
            or any(
                extension in question_lower
                for extension in (".pdf", ".doc", ".docx", ".txt", ".xls", ".xlsx", ".ppt", ".pptx")
            )
        )
        # Un seguimiento solo hereda el dominio SST si hay contexto previo,
        # no es un tema ajeno y realmente parece una continuación.
        is_follow_up = (
            bool(context_summary)
            and not is_off_topic
            and SSTDomainDetector.is_follow_up(question)
        )
        # La similitud vectorial por sí sola no basta para decidir el dominio:
        # un modelo de embeddings puede puntuar alto temas no relacionados.
        # Solo se usa como apoyo cuando la pregunta alude a un documento.
        document_by_similarity = (
            references_document and not is_off_topic and best_score >= 0.45
        )
        is_sst = (
            referenced_filename is not None
            or (keyword_sst and not is_off_topic)
            or is_follow_up
            or document_by_similarity
        )
        logger.info(
            "Dominio detectado: %s (score=%.3f, docs=%s)",
            "SST" if is_sst else "NO-SST",
            best_score,
            len(results),
        )

        # 4. Si NO es SST, responder sin buscar en PDFs
        if not is_sst:
            logger.info("Pregunta no relacionada con SST")
            return ResponseFormatter.format_non_sst_query_response()

        # 5. Para preguntas SST: verificar documentos
        if not has_documents:
            logger.warning("No hay documentos indexados")
            return ResponseFormatter.format_no_context_response()

        # 6. Si es SST pero no hubo resultados → contactos
        if not results:
            logger.info("No se encontraron resultados relevantes para pregunta SST")
            contact_info = DirectoryService.get_formatted_contact()
            return ResponseFormatter.format_sst_no_results_response(contact_info)

        try:
            # 7. Construir contexto
            context = RAGService.build_context(results)
            
            # 8. Generar respuesta
            # Construir prompt con contexto de sesión anterior si existe
            conversation_context = ""
            if context_summary:
                conversation_context = f"""CONTEXTO DE LA CONVERSACIÓN ANTERIOR:
{context_summary}

---

"""
            document_hint = ""
            if referenced_filename:
                document_hint = (
                    f"El usuario hace referencia al archivo «{referenced_filename}». "
                    "Los fragmentos de ese archivo están incluidos en el contexto. "
                    "Si la pregunta consiste solo en el nombre del archivo o pide "
                    "de qué trata, resume su contenido.\n\n"
                )

            prompt_text = f"""Responde la siguiente pregunta basándote ÚNICAMENTE en el contexto proporcionado.

{conversation_context}{document_hint}IMPORTANTE:
- Solo usa información del contexto
- NO incluyas referencias a fuentes, fragmentos, artículos o números dentro de tu respuesta
- Responde en Markdown (títulos, negritas, listas y tablas cuando aporten claridad)
- Usa tablas Markdown para comparaciones o datos estructurados
- Si te piden un diagrama, flujo, secuencia o mapa, responde con un bloque de código ```mermaid y sintaxis Mermaid válida
- En Mermaid, encierra entre comillas las etiquetas con paréntesis, comas, dos puntos o caracteres especiales, por ejemplo A["Texto (SST)"]
- No uses etiquetas HTML como <br>; usa saltos de línea Markdown
- Responde de forma clara y concisa
- Si la pregunta menciona o consiste en el nombre de un documento, resume de qué trata usando el contexto
- Las fuentes serán agregadas automáticamente al final
- Ten en cuenta la conversación anterior para mantener coherencia

Pregunta: {question}"""
            
            answer = generate(prompt_text, max_tokens=1200, context=context)
            
            # 9. Formatear respuesta final
            return ResponseFormatter.format_query_response(
                answer=answer,
                results=results,
                has_greeting_prefix=has_greeting
            )
            
        except Exception as e:
            logger.error(f"Error procesando consulta: {e}")
            raise
