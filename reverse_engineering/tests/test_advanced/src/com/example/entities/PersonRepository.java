package com.example.entities;

import com.example.foundation.Repository;
import java.util.ArrayList;
import java.util.List;

public class PersonRepository implements Repository<Person> {

    private List<Person> people = new ArrayList<>();

    @Override
    public Person findById(long id) {
        for (Person p : people) {
            if (p.getId() == id) return p;
        }
        return null;
    }

    @Override
    public List<Person> findAll() {
        return new ArrayList<>(people);
    }

    @Override
    public void save(Person entity) {
        people.add(entity);
    }

    @Override
    public void delete(Person entity) {
        people.remove(entity);
    }
}