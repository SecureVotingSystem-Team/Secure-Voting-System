
    CREATE TRIGGER protect_non_secret_closed_election
    
        BEFORE UPDATE ON elections
        WHEN OLD.privacy_mode = 'non_secret'
        AND OLD.status = 'closed'
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_election_delete
    
        BEFORE DELETE ON elections
        WHEN OLD.privacy_mode = 'non_secret'
        AND OLD.status != 'draft'
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_candidate_insert
    
        BEFORE INSERT ON candidates
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id = NEW.election_id
            AND privacy_mode = 'non_secret'
            AND status != 'draft'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_candidate_update
    
        BEFORE UPDATE ON candidates
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id IN (
                OLD.election_id, NEW.election_id
            )
            AND privacy_mode = 'non_secret'
            AND status != 'draft'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_candidate_delete
    
        BEFORE DELETE ON candidates
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id = OLD.election_id
            AND privacy_mode = 'non_secret'
            AND status != 'draft'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_original_vote_insert
    
        BEFORE INSERT ON votes
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id = NEW.election_id
            AND privacy_mode = 'non_secret'
            AND status != 'active'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_original_vote_update
    
        BEFORE UPDATE ON votes
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id IN (
                OLD.election_id, NEW.election_id
            )
            AND privacy_mode = 'non_secret'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_original_vote_delete
    
        BEFORE DELETE ON votes
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id = OLD.election_id
            AND privacy_mode = 'non_secret'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_record_delete
    
        BEFORE DELETE ON non_secret_votes
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_election_transition
    
        BEFORE UPDATE OF status ON elections
        WHEN OLD.privacy_mode = 'non_secret'
        AND NOT (
            NEW.status = OLD.status
            OR (
                OLD.status = 'draft'
                AND NEW.status = 'active'
            )
            OR (
                OLD.status = 'active'
                AND NEW.status = 'closed'
            )
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_election_identity
    
        BEFORE UPDATE OF id ON elections
        WHEN OLD.privacy_mode = 'non_secret'
        AND NEW.id IS NOT OLD.id
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    

    CREATE TRIGGER protect_non_secret_record_after_closure
    
        BEFORE INSERT ON non_secret_votes
        WHEN EXISTS (
            SELECT 1 FROM elections
            WHERE id = NEW.election_id
            AND privacy_mode = 'non_secret'
            AND status != 'active'
        )
    
    BEGIN
        SELECT RAISE(ABORT, 'NON_SECRET_ELECTION_PROTECTED');
    END;
    