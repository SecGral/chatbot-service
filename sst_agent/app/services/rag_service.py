"""
Servicio de RAG (Retrieval-Augmented Generation).
Operaciones de alto nivel para búsqueda y contexto.
"""
import logging
import os
from typing import List, Dict, Any, Optional

from sst_agent.app.rag.embeddings import embed_text
from sst_agent.app.rag import vector_db

logger = logging.getLogger(__name__)

# Constantes de configuración
MAX_CONTEXT_CHARS = 12000
MIN_REMAINING_CHARS = 200
DEFAULT_K = 8
NEIGHBOR_RADIUS = 1
FILE_EXTENSIONS = (".pdf", ".doc", ".docx", ".txt", ".xls", ".xlsx", ".ppt", ".pptx")


class RAGService:
    """Servicio de operaciones RAG de alto nivel."""

    @staticmethod
    def find_referenced_document(question: str) -> Optional[str]:
        """
        Detecta si la pregunta hace referencia explícita a un archivo indexado.

        Reconoce tanto el nombre completo como el nombre sin extensión, y
        también preguntas que sean únicamente el nombre del archivo.

        Args:
            question: Pregunta del usuario

        Returns:
            Optional[str]: Nombre del archivo indexado referenciado
        """
        try:
            filenames = vector_db.list_filenames()
        except Exception as e:
            logger.error(f"Error listando documentos: {e}")
            return None

        question_lower = question.strip().lower()
        for filename in filenames:
            filename_lower = filename.lower()
            if filename_lower in question_lower:
                return filename

            stem = os.path.splitext(filename_lower)[0]
            if len(stem) >= 6 and stem in question_lower:
                return filename

        return None

    @staticmethod
    def search_context(
        question: str,
        k: int = DEFAULT_K,
        filename: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Busca contexto relevante para una pregunta.
        
        Args:
            question: Pregunta del usuario
            k: Número de chunks a recuperar
            filename: Si se indica, restringe la búsqueda a ese documento
            
        Returns:
            List[Dict]: Resultados de búsqueda
        """
        logger.info(f"Buscando contexto para: {question[:50]}...")
        
        try:
            # Generar embedding de la pregunta
            q_vec = embed_text([question])[0].tolist()

            if filename:
                # Consulta sobre un documento concreto: buscar dentro de ese
                # documento y complementar con sus primeros chunks (portada,
                # introducción) para que preguntas genéricas ("¿de qué trata?")
                # tengan contexto suficiente.
                results = vector_db.search_similar(q_vec, k=k, filename=filename)
                existing = {r.get("chunk_index") for r in results}
                intro = [
                    chunk
                    for chunk in vector_db.get_document_chunks(filename, limit=3)
                    if chunk.get("chunk_index") not in existing
                ]
                results = intro + results
            else:
                # Buscar en la base de datos vectorial
                results = vector_db.search_similar(q_vec, k=k)

            results = RAGService._expand_neighbors(results, radius=NEIGHBOR_RADIUS)

            logger.info(f"Encontrados {len(results)} chunks relevantes")
            return results
            
        except Exception as e:
            logger.error(f"Error buscando contexto: {e}")
            raise

    @staticmethod
    def _expand_neighbors(
        results: List[Dict[str, Any]],
        radius: int = NEIGHBOR_RADIUS,
    ) -> List[Dict[str, Any]]:
        """
        Añade chunks vecinos a cada resultado para dar continuidad al contexto.

        Args:
            results: Resultados de búsqueda ordenados por relevancia
            radius: Cantidad de chunks anteriores/siguientes a incluir

        Returns:
            List[Dict]: Resultados con vecinos, sin duplicados
        """
        expanded: List[Dict[str, Any]] = []
        seen = set()

        for result in results:
            filename = result.get("file")
            chunk_index = result.get("chunk_index")

            if filename is None or chunk_index is None:
                key = (filename, chunk_index)
                if key not in seen:
                    seen.add(key)
                    expanded.append(result)
                continue

            group = []
            for index in range(chunk_index - radius, chunk_index + radius + 1):
                if index < 0:
                    continue
                key = (filename, index)
                if key in seen:
                    continue

                if index == chunk_index:
                    chunk = result
                else:
                    chunk = vector_db.get_chunk(filename, index)
                    if not chunk:
                        continue

                seen.add(key)
                group.append(chunk)

            group.sort(key=lambda item: item.get("chunk_index", 0))
            expanded.extend(group)

        return expanded
    
    @staticmethod
    def build_context(results: List[Dict[str, Any]]) -> str:
        """
        Construye un string de contexto a partir de los resultados.
        Con límite flexible de caracteres.
        
        Args:
            results: Resultados de búsqueda
            
        Returns:
            str: Contexto formateado
        """
        context_parts = []
        total_chars = 0
        
        for i, result in enumerate(results, 1):
            chunk_content = result.get('content', '')
            
            # Verificar si agregar este chunk excede el límite
            if total_chars + len(chunk_content) > MAX_CONTEXT_CHARS:
                remaining = MAX_CONTEXT_CHARS - total_chars
                
                # Solo agregar si quedan suficientes caracteres
                if remaining > MIN_REMAINING_CHARS:
                    chunk_content = chunk_content[:remaining]
                else:
                    break
            
            context_parts.append(
                f"[Fragmento {i} | Archivo: {result.get('file', 'desconocido')}]\n{chunk_content}"
            )
            total_chars += len(chunk_content)
        
        context = "\n\n---\n\n".join(context_parts)
        logger.info(f"Contexto construido: {total_chars} caracteres")
        
        return context
    
    @staticmethod
    def has_documents() -> bool:
        """
        Verifica si hay documentos indexados.
        
        Returns:
            bool: True si hay documentos
        """
        try:
            count = vector_db.get_indexed_count()
            return count > 0
        except Exception as e:
            logger.error(f"Error verificando documentos: {e}")
            raise
