package com.example.foundation;

import java.util.List;

public interface Repository<T> {
    T findById(long id);
    List<T> findAll();
    void save(T entity);
    void delete(T entity);
}