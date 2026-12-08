-- AI-collected web research is stored as a project document so later plans can cite it.
ALTER TABLE knowledge_documents MODIFY document_type ENUM('gdd','playtest','research') NOT NULL;
